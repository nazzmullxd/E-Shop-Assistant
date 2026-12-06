"""Order lifecycle, customer cancellation and atomic COD checkout."""

from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timedelta, UTC
from sqlalchemy.exc import IntegrityError
from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.models.audit import AuditLog
from app.models.commerce import CheckoutRequest, Order, OrderStatusHistory, PaymentTransaction, OrderItem
from app.repositories.orders import OrderRepository
from app.security.permissions import Permission, ensure_role_has_permissions
from app.services.authorization import authorized_actor, authorized_manager
from app.services.errors import (
    rollback_on_error,
    BusinessConflictError,
    InvalidPaginationError,
    PermissionDeniedError,
    ResourceNotFoundError,
)
from app.services.inventory_reservations import InventoryReservationService
from app.services.sessions import AuthenticatedPrincipal
import hashlib
import json
import re
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4
from app.schemas.orders import CODCheckoutRequest, CODCheckoutResponse, CheckoutOrderItemRead
from app.schemas.inventory_contracts import StockReservationCommand
from app.services.customer_cart import CustomerCartService
from app.services.delivery_serviceability import (
    calculate_delivery_price,
    DeliveryServiceabilityResolver,
)


_RESERVATION_TTL = timedelta(hours=24)
_MANAGER_TRANSITIONS = {
    "pending": "confirmed",
    "confirmed": "processing",
    "processing": "packed",
    "packed": "out_for_delivery",
    "out_for_delivery": "delivered",
}


@dataclass(frozen=True, slots=True)
class OrderMutationResult:
    order: Order
    changed: bool
    message: str


@dataclass(frozen=True, slots=True)
class PendingOrderExpiryResult:
    expired_orders: int
    skipped_orders: int


class OrderManagementService:
    """Owns order-level transactions; inventory primitives never commit themselves."""

    def __init__(self, uow: SqlAlchemyUnitOfWork) -> None:
        self.uow = uow
        self.reservations = InventoryReservationService(uow)

    def _actor(self, principal: AuthenticatedPrincipal, permission: Permission, *, lock: bool = True):
        return authorized_actor(self.uow, principal, permission, lock=lock)

    def _history(self, order: Order, *, old: str, new: str, actor_id: int | None, note: str | None) -> None:
        event = OrderStatusHistory(
            order_id=order.id, old_status=old, new_status=new,
            changed_by=actor_id, note=note,
        )
        order.status_history.append(event)
        self.uow.session.add(event)

    def _audit(self, *, actor_id: int | None, order: Order, action: str,
               before_status: str, after_status: str, **details: object) -> None:
        self.uow.audit_logs.add(AuditLog(
            actor_user_id=actor_id, entity_type="order", entity_id=str(order.id),
            action=action, before_data={"status": before_status},
            after_data={"status": after_status, **details},
        ))

    def list_manager_orders(
        self, *, principal: AuthenticatedPrincipal, limit: int = 20,
        offset: int = 0, status: str | None = None,
    ) -> tuple[list[Order], int]:
        authorized_manager(self.uow, principal, Permission.ORDERS_READ, lock=False)
        if not 1 <= limit <= 100 or offset < 0:
            raise InvalidPaginationError("limit must be 1–100 and offset cannot be negative.")
        return self.uow.orders.list_for_manager(limit=limit, offset=offset, status=status)

    def list_delivery_queue(
        self, *, principal: AuthenticatedPrincipal, limit: int = 20, offset: int = 0,
    ) -> tuple[list[Order], int]:
        authorized_manager(self.uow, principal, Permission.DELIVERY_MANAGE, lock=False)
        if not 1 <= limit <= 100 or offset < 0:
            raise InvalidPaginationError("limit must be 1–100 and offset cannot be negative.")
        return self.uow.orders.list_for_delivery_queue(limit=limit, offset=offset)

    def transition_delivery_order(
        self, *, principal: AuthenticatedPrincipal, order_id: int,
        target_status: str, note: str | None = None, cod_cash_collected: bool = False,
    ) -> OrderMutationResult:
        """Restrict the delivery desk to dispatch/delivery transitions only."""
        authorized_manager(self.uow, principal, Permission.DELIVERY_MANAGE, lock=False)
        if target_status not in {"out_for_delivery", "delivered"}:
            raise BusinessConflictError("The delivery desk can only dispatch or complete delivery.")
        return self.transition_manager_order(
            principal=principal, order_id=order_id, target_status=target_status,
            note=note, cod_cash_collected=cod_cash_collected,
        )

    def get_manager_order(self, *, principal: AuthenticatedPrincipal, order_id: int) -> Order:
        authorized_manager(self.uow, principal, Permission.ORDERS_READ, lock=False)
        order = self.uow.orders.get_for_manager(order_id=order_id)
        if order is None:
            raise ResourceNotFoundError("Order")
        return order

    def _order_reservation_rows(self, order: Order):
        return {
            item.id: self.uow.inventory_allocations.item_reservations(item.id)
            for item in sorted(order.items, key=lambda row: row.id)
        }

    def _release_pending_reservations(self, order: Order) -> None:
        """Release holds only; pending COD orders have not deducted physical stock."""
        for item_id, rows in self._order_reservation_rows(order).items():
            if not rows:
                continue  # legacy order item without a hold; no stock was deducted here
            states = {row.status for row in rows}
            if states == {"reserved"}:
                self.reservations.release_order_item(item_id)
            elif states.issubset({"released", "expired"}):
                continue  # terminal hold set; a retry is harmless
            else:
                raise BusinessConflictError(
                    "Order inventory holds are not in a cancellable state; reconcile before cancelling."
                )

    def _record_cancellation(self, order: Order, *, now: datetime, actor_id: int | None,
                             note: str, action: str) -> None:
        old = order.status
        order.status = "cancelled"
        order.cancelled_at = now
        order.updated_at = now
        self._history(order, old=old, new="cancelled", actor_id=actor_id, note=note)
        self._audit(actor_id=actor_id, order=order, action=action,
                    before_status=old, after_status="cancelled")

    def _cancel_locked_order(self, order: Order, *, actor_id: int | None, note: str,
                             action: str) -> OrderMutationResult:
        if order.status == "cancelled":
            self.uow.rollback()
            return OrderMutationResult(order, False, "Order is already cancelled.")
        if order.status != "pending":
            raise BusinessConflictError("Only pending orders can be cancelled in the MVP.")
        self._release_pending_reservations(order)
        now = self.uow.inventory_writes.db_now()
        self._record_cancellation(order, now=now, actor_id=actor_id, note=note, action=action)
        self.uow.flush()
        self.uow.commit()
        return OrderMutationResult(order, True, "Order cancelled.")

    def cancel_customer_order(self, *, principal: AuthenticatedPrincipal, order_id: int) -> OrderMutationResult:
        try:
            actor = self._actor(principal, Permission.CUSTOMER_ORDERS_CANCEL_OWN)
            if actor.role != "customer":
                raise PermissionDeniedError()
            order = self.uow.orders.get_for_customer_for_update(
                order_id=order_id, customer_id=actor.id,
            )
            if order is None:
                raise ResourceNotFoundError("Order")
            return self._cancel_locked_order(
                order, actor_id=actor.id, note="Cancelled by customer.",
                action="order.cancelled.customer",
            )
        except Exception:
            if not self.uow.committed:
                self.uow.rollback()
            raise

    def cancel_manager_order(
        self, *, principal: AuthenticatedPrincipal, order_id: int, reason: str,
    ) -> OrderMutationResult:
        try:
            actor = self._actor(principal, Permission.ORDERS_CANCEL)
            order = self.uow.orders.get_for_update(order_id=order_id)
            if order is None:
                raise ResourceNotFoundError("Order")
            return self._cancel_locked_order(
                order, actor_id=actor.id, note=reason,
                action="order.cancelled.manager",
            )
        except Exception:
            if not self.uow.committed:
                self.uow.rollback()
            raise

    def _expire_order_holds(self, order: Order, *, now) -> None:
        rows_by_item = self._order_reservation_rows(order)
        if not order.items or any(not rows for rows in rows_by_item.values()):
            raise BusinessConflictError("Order has missing inventory reservations; reconcile before confirmation.")
        for item_id, rows in rows_by_item.items():
            states = {row.status for row in rows}
            if states == {"expired"}:
                if any(row.expires_at > now for row in rows):
                    raise BusinessConflictError("Expired reservation has an invalid future deadline.")
                continue
            if states != {"reserved"} or any(row.expires_at > now for row in rows):
                raise BusinessConflictError("Order reservations have an inconsistent expiry state.")
        for item_id, rows in rows_by_item.items():
            if any(row.status == "reserved" for row in rows):
                self.reservations.expire_order_item(item_id)

    def _confirmation_expired(self, order: Order, *, now) -> bool:
        """Return true only when every order-item hold is terminally due."""
        rows_by_item = self._order_reservation_rows(order)
        if not order.items or any(not rows for rows in rows_by_item.values()):
            raise BusinessConflictError("Order has missing inventory reservations; reconcile before confirmation.")
        expired_any = False
        for rows in rows_by_item.values():
            states = {row.status for row in rows}
            if states == {"expired"}:
                if any(row.expires_at > now for row in rows):
                    raise BusinessConflictError("Expired reservation has an invalid future deadline.")
                expired_any = True
            elif states == {"reserved"}:
                if any(row.expires_at <= now for row in rows):
                    if any(row.expires_at > now for row in rows):
                        raise BusinessConflictError("An order-item reservation has mixed expiry deadlines.")
                    expired_any = True
            else:
                raise BusinessConflictError("Order reservations are not in a confirmable state.")
        if expired_any:
            # All items must be due before the order can be auto-cancelled.
            for rows in rows_by_item.values():
                if any(row.status == "reserved" and row.expires_at > now for row in rows):
                    raise BusinessConflictError("Order reservations have inconsistent expiry deadlines.")
        return expired_any

    def transition_manager_order(
        self, *, principal: AuthenticatedPrincipal, order_id: int,
        target_status: str, note: str | None = None, cod_cash_collected: bool = False,
    ) -> OrderMutationResult:
        try:
            actor = self._actor(principal, Permission.ORDERS_FULFILL)
            order = self.uow.orders.get_for_update(order_id=order_id)
            if order is None:
                raise ResourceNotFoundError("Order")
            if target_status == order.status:
                if target_status == "delivered" and order.payment_status != "paid":
                    raise BusinessConflictError("Delivered COD order is missing its cash-collection record.")
                self.uow.rollback()
                return OrderMutationResult(order, False, "Order already has the requested status.")
            expected = _MANAGER_TRANSITIONS.get(order.status)
            if expected != target_status:
                raise BusinessConflictError("This order status transition is not permitted.")
            if target_status == "delivered":
                if not cod_cash_collected or order.payment_method != "cod":
                    raise BusinessConflictError("Confirm cash collection for this COD order before delivery.")
                if order.payment_status != "unpaid" or order.paid_amount != 0:
                    raise BusinessConflictError("COD payment has already been recorded or requires reconciliation.")

            now = self.uow.inventory_writes.db_now()
            if target_status == "confirmed":
                if self._confirmation_expired(order, now=now):
                    self._expire_order_holds(order, now=now)
                    self._record_cancellation(
                        order, now=now, actor_id=actor.id, action="order.expired_before_confirmation",
                        note="Order automatically cancelled because its stock reservation expired before confirmation.",
                    )
                    self.uow.flush()
                    self.uow.commit()
                    return OrderMutationResult(
                        order, True,
                        "Order was automatically cancelled because its stock reservation expired before confirmation.",
                    )

            old = order.status
            order.status = target_status
            order.updated_at = now
            if target_status == "confirmed":
                self.uow.flush()
                for item in sorted(order.items, key=lambda row: (row.variant_id or 0, row.id)):
                    self.reservations.consume_order_item(item.id)
            if target_status == "delivered":
                order.payment_status = "paid"
                order.paid_amount = order.total_amount
                self.uow.session.add(PaymentTransaction(
                    order_id=order.id, gateway="cash_on_delivery",
                    transaction_id=f"COD-COLLECTED-{order.order_number}",
                    idempotency_key=f"cod-cash-collected-{order.id}",
                    amount=order.total_amount, currency=order.currency,
                    status="validated", gateway_metadata={},
                    sanitized_response={"confirmation": "manager_confirmed_cash_collection"},
                ))
            status_note = note
            if target_status == "delivered" and not status_note:
                status_note = "Cash-on-delivery payment collected."
            self._history(order, old=old, new=target_status, actor_id=actor.id, note=status_note)
            self._audit(
                actor_id=actor.id, order=order, action="order.status.changed",
                before_status=old, after_status=target_status,
                cod_cash_collected=(target_status == "delivered"),
            )
            self.uow.flush()
            self.uow.commit()
            return OrderMutationResult(order, True, "Order status updated.")
        except IntegrityError:
            self.uow.rollback()
            raise BusinessConflictError("Order status conflicts with an existing committed operation.") from None
        except Exception:
            if not self.uow.committed:
                self.uow.rollback()
            raise

    @staticmethod
    def _worker_can_expire(rows, *, now: datetime) -> bool:
        states = {row.status for row in rows}
        return states == {"released"} or (
            states in ({"reserved"}, {"expired"}) and not any(row.expires_at > now for row in rows)
        )

    def expire_due_pending_orders(self, *, limit: int = 100) -> PendingOrderExpiryResult:
        """Expire whole pending COD orders and all their holds in one transaction."""
        if not 1 <= limit <= 1000:
            raise ValueError("Expiry batch size must be between 1 and 1000.")
        try:
            now = self.uow.inventory_writes.db_now()
            candidates = self.uow.orders.pending_expiry_candidates(
                created_before=now - _RESERVATION_TTL, limit=limit,
            )
            expired = 0
            skipped = 0
            for order_id in candidates:
                order = self.uow.orders.get_for_update(order_id=order_id)
                if order is None or order.status != "pending":
                    continue
                rows_by_item = self._order_reservation_rows(order)
                # Do not silently repair legacy/malformed orders or partially
                # release a split FEFO item. A manual reconciliation is safer.
                if not order.items or any(not rows for rows in rows_by_item.values()):
                    skipped += 1
                    continue
                if any(not self._worker_can_expire(rows, now=now) for rows in rows_by_item.values()):
                    skipped += 1
                    continue
                for item_id, rows in rows_by_item.items():
                    if {row.status for row in rows} == {"reserved"}:
                        self.reservations.expire_order_item(item_id)
                self._record_cancellation(
                    order, now=now, actor_id=None, action="order.expired",
                    note="Order automatically cancelled because its stock reservation expired.",
                )
                expired += 1
            if expired:
                self.uow.flush()
                self.uow.commit()
            else:
                self.uow.rollback()
            return PendingOrderExpiryResult(expired_orders=expired, skipped_orders=skipped)
        except Exception:
            if not self.uow.committed:
                self.uow.rollback()
            raise


class CustomerOrderService:
    def __init__(self, orders: OrderRepository) -> None:
        self.orders = orders

    def get_order(self, *, order_id: int, customer_id: int) -> Order:
        """Return only an order owned by the authenticated customer.

        Returning the same 404 for missing and non-owned orders avoids exposing
        whether another customer's order identifier exists.
        """
        order = self.orders.get_for_customer(order_id=order_id, customer_id=customer_id)
        if order is None:
            raise ResourceNotFoundError("Order")
        return order

    def list_orders(
        self, *, customer_id: int, limit: int = 20, offset: int = 0
    ) -> list[Order]:
        if not 1 <= limit <= 100:
            raise InvalidPaginationError("limit must be between 1 and 100")
        if offset < 0:
            raise InvalidPaginationError("offset cannot be negative")
        return self.orders.list_for_customer(
            customer_id=customer_id,
            limit=limit,
            offset=offset,
        )


    def count_orders(self, *, customer_id: int) -> int:
        """Count only the authenticated customer's orders for pagination."""
        return self.orders.count_for_customer(customer_id=customer_id)


_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{7,127}\Z", re.ASCII)
_CENTS = Decimal("0.01")
_MAX_TOTAL = Decimal("9999999999.99")


def _money(value: Decimal) -> Decimal:
    amount = Decimal(value).quantize(_CENTS, rounding=ROUND_HALF_UP)
    if not amount.is_finite() or amount < 0 or amount > _MAX_TOTAL:
        raise BusinessConflictError("The calculated amount is not supported.")
    return amount


class CODCheckoutService:
    def __init__(self, *, uow: SqlAlchemyUnitOfWork) -> None:
        self.uow = uow
        self.resolver = DeliveryServiceabilityResolver(uow.delivery_zone_coverages)
        self.cart_service = CustomerCartService(uow=uow)
        self.reservations = InventoryReservationService(uow)

    @staticmethod
    def _hash(payload: CODCheckoutRequest) -> str:
        body = payload.model_dump(mode="json", exclude_none=False)
        return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    @staticmethod
    def _response(order: Order, *, replayed: bool = False) -> CODCheckoutResponse:
        return CODCheckoutResponse(
            order_id=order.id, order_number=order.order_number,
            status=order.status, payment_method="cod", payment_status=order.payment_status,
            address_id=order.address_id, delivery_zone_id=order.delivery_zone_id,
            subtotal_amount=order.subtotal_amount, delivery_fee=order.delivery_fee,
            total_amount=order.total_amount, created_at=order.created_at,
            replayed=replayed,
            items=[CheckoutOrderItemRead(
                product_name=line.product_name_snapshot,
                variant_name=line.variant_name_snapshot, sku=line.sku_snapshot,
                quantity=line.quantity, unit_code=line.unit_code_snapshot,
                unit_price=line.unit_price, line_total=line.line_total,
            ) for line in order.items],
        )

    def place_order(
        self, *, principal: AuthenticatedPrincipal, payload: CODCheckoutRequest,
        idempotency_key: str,
    ) -> CODCheckoutResponse:
        ensure_role_has_permissions(principal.user.role, Permission.CUSTOMER_CART_MANAGE_OWN)
        if not _KEY.fullmatch(idempotency_key):
            raise BusinessConflictError("A valid 8–128 character Idempotency-Key is required.")
        customer_id = principal.user.id  # persisted, validated session principal, never request payload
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
                    raise BusinessConflictError("The checkout key has already been used with a different request.")
                # Reusing an old key for a subsequent populated cart must not
                # silently show the old purchase as if the new cart checked out.
                newer_cart = self.uow.carts.get_active(customer_id)
                if newer_cart is not None and newer_cart.items:
                    raise BusinessConflictError("Use a new checkout key for a new cart.")
                existing = self.uow.orders.get_for_customer(
                    customer_id=customer_id, order_id=prior.order_id,
                )
                if existing is None:
                    raise BusinessConflictError("The original checkout order is unavailable.")
                return self._response(existing, replayed=True)

            cart = self.uow.carts.get_active(customer_id, for_update=True)
            if cart is None or not cart.items:
                raise BusinessConflictError("Add a product to your cart before checkout.")
            address = self.uow.customer_addresses.get_owned_by_id_for_update(
                user_id=customer_id, address_id=payload.address_id,
            )
            if address is None:
                # Same 404 for nonexistent and another customer's saved addresses.
                raise ResourceNotFoundError("Delivery address")
            coverage = self.resolver.check(
                city=address.city, area=address.area, postal_code=address.postal_code,
            )
            if not coverage.serviceable or coverage.zone_id is None:
                raise BusinessConflictError("This address is outside the configured delivery coverage.")
            zone = self.uow.orders.lock_delivery_zone(coverage.zone_id)
            if zone is None:
                raise BusinessConflictError("Delivery is not available in the selected zone.")
            # Recheck after acquiring the zone lock (coverage changes are not inferred).
            latest_coverage = self.resolver.check(
                city=address.city, area=address.area, postal_code=address.postal_code,
            )
            if not latest_coverage.serviceable or latest_coverage.zone_id != zone.id:
                raise BusinessConflictError("Delivery availability changed. Please try again.")

            # Sort locks to prevent different carts acquiring product/variant rows
            # in opposite orders. Product/category state is refreshed under locks.
            lines = sorted(cart.items, key=lambda line: line.variant_id)
            variants = [line.variant for line in lines]
            product_ids = sorted({v.product_id for v in variants})
            category_ids = sorted({v.product.category_id for v in variants
                                   if v.product and v.product.category_id is not None})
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
            projection, blockers = self.cart_service._build_projection(cart)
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
                order_number="COD-" + uuid4().hex.upper(), customer_id=customer_id,
                address_id=address.id, delivery_zone_id=zone.id,
                recipient_name_snapshot=address.recipient_name,
                recipient_phone_snapshot=address.phone,
                address_line1_snapshot=address.address_line1,
                address_line2_snapshot=address.address_line2,
                area_snapshot=address.area, city_snapshot=address.city,
                postal_code_snapshot=address.postal_code,
                delivery_instructions=address.delivery_instructions,
                subtotal_amount=subtotal, discount_amount=Decimal("0.00"),
                delivery_fee=fee, total_amount=total, currency="BDT",
                status="pending", payment_method="cod", payment_status="unpaid",
                paid_amount=Decimal("0.00"), customer_note=payload.customer_note,
            )
            self.uow.session.add(order)
            self.uow.flush()
            for line in lines:
                variant = locked_variants[line.variant_id]
                quantity = Decimal(line.quantity)
                price = _money(variant.price)
                line_total = _money(quantity * price)
                item = OrderItem(
                    order_id=order.id, product_id=variant.product_id,
                    variant_id=variant.id, product_name_snapshot=variant.product.name,
                    variant_name_snapshot=variant.variant_name, sku_snapshot=variant.sku,
                    unit_code_snapshot=variant.unit_code,
                    package_content_snapshot=(
                        f"{variant.package_content_quantity} {variant.package_content_unit_code}"
                        if variant.package_content_quantity is not None else None
                    ),
                    quantity=quantity, unit_price=price, line_total=line_total,
                )
                self.uow.session.add(item)
                order.items.append(item)
            self.uow.flush()
            # The FEFO allocator rechecks sellable batch stock under locks. Any
            # failure rolls back the whole order, receipt, cart change and holds.
            expires = datetime.now(UTC) + _RESERVATION_TTL
            for item in sorted(order.items, key=lambda row: row.variant_id):
                self.reservations.reserve(StockReservationCommand(
                    order_item_id=item.id, quantity=item.quantity, expires_at=expires,
                ))
            self.uow.session.add(OrderStatusHistory(
                order_id=order.id, old_status=None, new_status="pending",
                changed_by=customer_id, note="COD checkout placed",
            ))
            cart.status = "converted"
            cart.updated_at = datetime.now(UTC)
            self.uow.orders.add_receipt(CheckoutRequest(
                customer_id=customer_id, idempotency_key=idempotency_key,
                request_hash=request_hash, order_id=order.id,
            ))
            self.uow.audit_logs.add(AuditLog(
                actor_user_id=customer_id, action="checkout.cod.created",
                entity_type="order", entity_id=str(order.id),
                after_data={"cart_id": cart.id, "line_count": len(order.items),
                            "payment_method": "cod"},
            ))
            self.uow.flush()
            result = self._response(order)
            self.uow.commit()
            return result
