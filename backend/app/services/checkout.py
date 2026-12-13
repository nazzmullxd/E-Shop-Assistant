"""Atomic customer-owned COD checkout with durable retry receipts."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import uuid4

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.errors import (
    BusinessConflictError,
    ResourceNotFoundError,
    rollback_on_error,
)
from app.models.audit import AuditLog
from app.models.commerce import (
    CheckoutRequest,
    Order,
    OrderItem,
    OrderStatusHistory,
)
from app.schemas.inventory_contracts import StockReservationCommand
from app.schemas.orders import CheckoutOrderItemRead, CODCheckoutRequest, CODCheckoutResponse
from app.security.permissions import Permission, ensure_role_has_permissions
from app.services.customer_cart import CustomerCartService
from app.services.delivery_serviceability import (
    DeliveryServiceabilityResolver,
    calculate_delivery_price,
)
from app.services.inventory_reservations import InventoryReservationService
from app.services.order_management import PENDING_ORDER_TTL
from app.services.sessions import AuthenticatedPrincipal

_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{7,127}\Z", re.ASCII)
_CENTS = Decimal("0.01")
_MAX_TOTAL = Decimal("9999999999.99")


def _money(value: Decimal) -> Decimal:
    amount = Decimal(value).quantize(_CENTS, rounding=ROUND_HALF_UP)
    if not amount.is_finite() or amount < 0 or amount > _MAX_TOTAL:
        raise BusinessConflictError("The calculated amount is not supported.")
    return amount


class CODCheckoutService:
    def __init__(self, uow: SqlAlchemyUnitOfWork) -> None:
        self.uow = uow
        self.resolver = DeliveryServiceabilityResolver(uow.delivery_zone_coverages)
        self.cart_service = CustomerCartService(uow=uow)
        self.reservations = InventoryReservationService(uow)

    @staticmethod
    def _hash(payload: CODCheckoutRequest) -> str:
        body = payload.model_dump(mode="json", exclude_none=False)
        return hashlib.sha256(
            json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()

    @staticmethod
    def _response(order: Order, *, replayed: bool = False) -> CODCheckoutResponse:
        return CODCheckoutResponse(
            order_id=order.id,
            order_number=order.order_number,
            status=order.status,
            payment_method="cod",
            payment_status=order.payment_status,
            address_id=order.address_id,
            delivery_zone_id=order.delivery_zone_id,
            subtotal_amount=order.subtotal_amount,
            delivery_fee=order.delivery_fee,
            total_amount=order.total_amount,
            created_at=order.created_at,
            replayed=replayed,
            items=[
                CheckoutOrderItemRead(
                    product_name=line.product_name_snapshot,
                    variant_name=line.variant_name_snapshot,
                    sku=line.sku_snapshot,
                    quantity=line.quantity,
                    unit_code=line.unit_code_snapshot,
                    unit_price=line.unit_price,
                    line_total=line.line_total,
                )
                for line in order.items
            ],
        )

    def place_order(
        self,
        *,
        principal: AuthenticatedPrincipal,
        payload: CODCheckoutRequest,
        idempotency_key: str,
    ) -> CODCheckoutResponse:
        ensure_role_has_permissions(principal.user.role, Permission.CUSTOMER_CART_MANAGE_OWN)
        if not _KEY.fullmatch(idempotency_key):
            raise BusinessConflictError("A valid 8–128 character Idempotency-Key is required.")
        customer_id = (
            principal.user.id
        )  # persisted, validated session principal, never request payload
        request_hash = self._hash(payload)
        with rollback_on_error(self.uow):
            # Lock customer before checking retry receipts or the active cart.
            # This serializes checkout against the customer's cart/address mutations.
            customer = self.uow.users.get_active_customer_by_id_for_update(customer_id)
            if customer is None:
                raise ResourceNotFoundError("Customer account")
            prior = self.uow.orders.get_request(customer_id=customer_id, key=idempotency_key)
            if prior is not None:
                if prior.request_hash != request_hash:
                    raise BusinessConflictError(
                        "The checkout key has already been used with a different request."
                    )
                # Reusing an old key for a subsequent populated cart must not
                # silently show the old purchase as if the new cart checked out.
                newer_cart = self.uow.carts.get_active(customer_id)
                if newer_cart is not None and newer_cart.items:
                    raise BusinessConflictError("Use a new checkout key for a new cart.")
                existing = self.uow.orders.get_for_customer(
                    customer_id=customer_id,
                    order_id=prior.order_id,
                )
                if existing is None:
                    raise BusinessConflictError("The original checkout order is unavailable.")
                return self._response(existing, replayed=True)

            cart = self.uow.carts.get_active(customer_id, for_update=True)
            if cart is None or not cart.items:
                raise BusinessConflictError("Add a product to your cart before checkout.")
            address = self.uow.customer_addresses.get_owned_by_id_for_update(
                user_id=customer_id,
                address_id=payload.address_id,
            )
            if address is None:
                # Same 404 for nonexistent and another customer's saved addresses.
                raise ResourceNotFoundError("Delivery address")
            coverage = self.resolver.check(
                city=address.city,
                area=address.area,
                postal_code=address.postal_code,
            )
            if not coverage.serviceable or coverage.zone_id is None:
                raise BusinessConflictError(
                    "This address is outside the configured delivery coverage."
                )
            zone = self.uow.orders.lock_delivery_zone(coverage.zone_id)
            if zone is None:
                raise BusinessConflictError("Delivery is not available in the selected zone.")
            # Recheck after acquiring the zone lock (coverage changes are not inferred).
            latest_coverage = self.resolver.check(
                city=address.city,
                area=address.area,
                postal_code=address.postal_code,
            )
            if not latest_coverage.serviceable or latest_coverage.zone_id != zone.id:
                raise BusinessConflictError("Delivery availability changed. Please try again.")

            # Sort locks to prevent different carts acquiring product/variant rows
            # in opposite orders. Product/category state is refreshed under locks.
            lines = sorted(cart.items, key=lambda line: line.variant_id)
            variants = [line.variant for line in lines]
            product_ids = sorted({v.product_id for v in variants})
            category_ids = sorted(
                {
                    v.product.category_id
                    for v in variants
                    if v.product and v.product.category_id is not None
                }
            )
            for cid in category_ids:
                self.uow.orders.lock_category(cid)
            for pid in product_ids:
                self.uow.orders.lock_product(pid)
            locked_variants = {}
            for line in lines:
                locked = self.uow.inventory_writes.lock_variant(line.variant_id)
                if locked is None:
                    raise BusinessConflictError("A cart variant is no longer available.")
                locked_variants[line.variant_id] = locked
            # Price and availability are freshly retrieved after row locks.
            projection, blockers = self.cart_service.project_cart(cart)
            if blockers or not projection.can_checkout:
                reason = blockers[0].message if blockers else "Cart is not ready for checkout."
                raise BusinessConflictError(reason)
            subtotal = _money(projection.subtotal_amount)
            delivery_price = calculate_delivery_price(subtotal=subtotal, zone=zone)
            if not delivery_price.meets_minimum_order:
                raise BusinessConflictError("The order does not meet the delivery-zone minimum.")
            # The zone row is locked above. Persist this exact fee/total snapshot
            # on the order; later zone-price edits never rewrite an existing order.
            fee = delivery_price.delivery_fee
            total = delivery_price.total_amount

            order = Order(
                order_number="COD-" + uuid4().hex.upper(),
                customer_id=customer_id,
                address_id=address.id,
                delivery_zone_id=zone.id,
                recipient_name_snapshot=address.recipient_name,
                recipient_phone_snapshot=address.phone,
                address_line1_snapshot=address.address_line1,
                address_line2_snapshot=address.address_line2,
                area_snapshot=address.area,
                city_snapshot=address.city,
                postal_code_snapshot=address.postal_code,
                delivery_instructions=address.delivery_instructions,
                subtotal_amount=subtotal,
                discount_amount=Decimal("0.00"),
                delivery_fee=fee,
                total_amount=total,
                currency="BDT",
                status="pending",
                payment_method="cod",
                payment_status="unpaid",
                paid_amount=Decimal("0.00"),
                customer_note=payload.customer_note,
            )
            self.uow.session.add(order)
            self.uow.flush()
            for line in lines:
                variant = locked_variants[line.variant_id]
                quantity = Decimal(line.quantity)
                price = _money(variant.price)
                line_total = _money(quantity * price)
                item = OrderItem(
                    order_id=order.id,
                    product_id=variant.product_id,
                    variant_id=variant.id,
                    product_name_snapshot=variant.product.name,
                    variant_name_snapshot=variant.variant_name,
                    sku_snapshot=variant.sku,
                    unit_code_snapshot=variant.unit_code,
                    package_content_snapshot=(
                        f"{variant.package_content_quantity} {variant.package_content_unit_code}"
                        if variant.package_content_quantity is not None
                        else None
                    ),
                    quantity=quantity,
                    unit_price=price,
                    line_total=line_total,
                )
                self.uow.session.add(item)
                order.items.append(item)
            self.uow.flush()
            # The FEFO allocator rechecks sellable batch stock under locks. Any
            # failure rolls back the whole order, receipt, cart change and holds.
            expires = datetime.now(UTC) + PENDING_ORDER_TTL
            for item in sorted(order.items, key=lambda row: row.variant_id):
                self.reservations.reserve(
                    StockReservationCommand(
                        order_item_id=item.id,
                        quantity=item.quantity,
                        expires_at=expires,
                    )
                )
            self.uow.session.add(
                OrderStatusHistory(
                    order_id=order.id,
                    old_status=None,
                    new_status="pending",
                    changed_by=customer_id,
                    note="COD checkout placed",
                )
            )
            cart.status = "converted"
            cart.updated_at = datetime.now(UTC)
            self.uow.orders.add_receipt(
                CheckoutRequest(
                    customer_id=customer_id,
                    idempotency_key=idempotency_key,
                    request_hash=request_hash,
                    order_id=order.id,
                )
            )
            self.uow.audit_logs.add(
                AuditLog(
                    actor_user_id=customer_id,
                    action="checkout.cod.created",
                    entity_type="order",
                    entity_id=str(order.id),
                    after_data={
                        "cart_id": cart.id,
                        "line_count": len(order.items),
                        "payment_method": "cod",
                    },
                )
            )
            self.uow.flush()
            result = self._response(order)
            self.uow.commit()
            return result
