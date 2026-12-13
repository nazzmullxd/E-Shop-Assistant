"""authenticated-customer cart CRUD; carts do not hold or deduct stock."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.errors import BusinessConflictError, ResourceNotFoundError, rollback_on_error
from app.models.audit import AuditLog
from app.models.commerce import Cart
from app.schemas.cart import (
    CartItemRead,
    CartItemUpsertRequest,
    CartQuoteBlocker,
    CartQuoteRead,
    CartRead,
)
from app.schemas.delivery import CustomerCartDeliveryQuoteRead, DeliveryZoneQuoteRead
from app.security.permissions import Permission, ensure_role_has_permissions
from app.services.delivery_serviceability import (
    DeliveryServiceabilityResolver,
    calculate_delivery_price,
)
from app.services.sessions import AuthenticatedPrincipal


class CustomerCartService:
    def __init__(self, *, uow: SqlAlchemyUnitOfWork) -> None:
        self.uow = uow

    @staticmethod
    def _customer_id(principal: AuthenticatedPrincipal) -> int:
        ensure_role_has_permissions(principal.user.role, Permission.CUSTOMER_CART_MANAGE_OWN)
        return principal.user.id

    def _validate_customer(self, user_id: int, *, lock: bool = False) -> None:
        lookup = (
            self.uow.users.get_active_customer_by_id_for_update
            if lock
            else self.uow.users.get_active_customer_by_id
        )
        if lookup(user_id) is None:
            raise ResourceNotFoundError("Customer account")

    @staticmethod
    def _purchasable(variant) -> bool:
        product = variant.product
        return bool(
            variant.is_active
            and product
            and product.is_active
            and (product.category is None or product.category.is_active)
        )

    def project_cart(self, cart: Cart | None) -> tuple[CartRead, list[CartQuoteBlocker]]:
        """One authoritative read for both the cart summary and checkout quote.

        Prices and stock come from the database; nothing here reserves inventory
        or guarantees prices across later checkout requests.
        """
        lines = (
            sorted(
                cart.items,
                key=lambda line: (
                    line.created_at or datetime.min.replace(tzinfo=UTC),
                    line.id or 0,
                ),
            )
            if cart
            else []
        )
        quantities = self.uow.carts.get_available_quantities([line.variant_id for line in lines])
        items: list[CartItemRead] = []
        blockers: list[CartQuoteBlocker] = []
        subtotal = Decimal("0.00")
        for line in lines:
            variant = line.variant
            unit_price = Decimal(variant.price)
            quantity = Decimal(line.quantity)
            line_total = (quantity * unit_price).quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP,
            )
            if line_total >= Decimal("10000000000") or subtotal + line_total >= Decimal(
                "10000000000"
            ):
                raise BusinessConflictError("The cart total exceeds the supported amount.")
            available = max(Decimal("0"), quantities.get(line.variant_id, Decimal("0")))
            if not self._purchasable(variant):
                availability = "inactive"
                issue = ("inactive_product", "This product or variant is no longer available.")
            elif available <= 0:
                availability = "out_of_stock"
                issue = ("out_of_stock", "This item is currently out of stock.")
            elif available < quantity:
                availability = "insufficient_stock"
                issue = ("insufficient_stock", "Not enough stock is available for this quantity.")
            else:
                availability = "available"
                issue = None
            items.append(
                CartItemRead(
                    variant_id=line.variant_id,
                    product_id=variant.product_id,
                    product_name=variant.product.name,
                    variant_name=variant.variant_name,
                    unit_code=variant.unit_code,
                    quantity=quantity,
                    unit_price=unit_price,
                    line_total=line_total,
                    available_quantity=available,
                    availability=availability,
                )
            )
            if issue is not None:
                blockers.append(
                    CartQuoteBlocker(
                        code=issue[0],
                        variant_id=line.variant_id,
                        message=issue[1],
                    )
                )
            if not variant.allow_fractional_quantity and quantity != quantity.to_integral_value():
                blockers.append(
                    CartQuoteBlocker(
                        code="invalid_quantity",
                        variant_id=line.variant_id,
                        message="This variant only supports whole-number quantities.",
                    )
                )
            # Zero is permitted by the historical catalog schema, but a free
            # purchase has not been approved under the MVP's COD policy.
            if unit_price == 0:
                blockers.append(
                    CartQuoteBlocker(
                        code="unpriced_item",
                        variant_id=line.variant_id,
                        message="This item needs a valid positive price before checkout.",
                    )
                )
            subtotal += line_total
        if not items:
            blockers.append(
                CartQuoteBlocker(
                    code="empty_cart",
                    message="Add at least one item to check out.",
                )
            )
        cart_read = CartRead(
            cart_id=cart.id if cart else None,
            items=items,
            subtotal_amount=subtotal,
            can_checkout=not blockers,
            priced_at=datetime.now(UTC),
        )
        return cart_read, blockers

    def _project(self, cart: Cart | None) -> CartRead:
        return self.project_cart(cart)[0]

    def get_quote(self, *, principal: AuthenticatedPrincipal) -> CartQuoteRead:
        """No writes, cart creation, inventory holds, or price guarantees."""
        user_id = self._customer_id(principal)
        self._validate_customer(user_id)
        cart, blockers = self.project_cart(self.uow.carts.get_active(user_id))
        return CartQuoteRead(**cart.model_dump(), blockers=blockers)

    def get_delivery_quote(
        self,
        *,
        principal: AuthenticatedPrincipal,
        address_id: int,
    ) -> CustomerCartDeliveryQuoteRead:
        """Return a non-binding address-specific fee using current cart prices.

        Checkout must repeat coverage, zone activity, minimum-order and fee
        calculations while holding the delivery-zone row lock.
        """
        user_id = self._customer_id(principal)
        self._validate_customer(user_id)
        address = self.uow.customer_addresses.get_owned_by_id(
            user_id=user_id,
            address_id=address_id,
        )
        if address is None:
            raise ResourceNotFoundError("Delivery address")

        cart = self.uow.carts.get_active(user_id)
        cart_read, blockers = self.project_cart(cart)
        resolver = DeliveryServiceabilityResolver(self.uow.delivery_zone_coverages)
        coverage = resolver.check(
            city=address.city,
            area=address.area,
            postal_code=address.postal_code,
        )
        now = datetime.now(UTC)
        common = {
            "address_id": address_id,
            "subtotal_amount": cart_read.subtotal_amount,
            "blockers": blockers,
            "priced_at": now,
        }
        covered = coverage.serviceable and coverage.zone_id is not None
        zone = self.uow.delivery_zones.get_active_by_id(coverage.zone_id) if covered else None
        if zone is None:
            return CustomerCartDeliveryQuoteRead(
                **common,
                serviceable=False,
                reason="DELIVERY_ZONE_UNAVAILABLE" if covered else coverage.reason,
                delivery_zone=None,
                delivery_fee=None,
                total_amount=None,
                minimum_order_amount=None,
                free_delivery_threshold=None,
                free_delivery_applied=False,
                meets_minimum_order=False,
                can_checkout=False,
            )
        pricing = calculate_delivery_price(subtotal=cart_read.subtotal_amount, zone=zone)
        meets_minimum = pricing.meets_minimum_order
        return CustomerCartDeliveryQuoteRead(
            **common,
            serviceable=True,
            reason="SERVICEABLE" if meets_minimum else "MINIMUM_ORDER_NOT_MET",
            delivery_zone=DeliveryZoneQuoteRead(
                id=zone.id,
                code=zone.code,
                name=zone.name,
            ),
            delivery_fee=pricing.delivery_fee,
            total_amount=pricing.total_amount,
            minimum_order_amount=pricing.minimum_order_amount,
            free_delivery_threshold=pricing.free_delivery_threshold,
            free_delivery_applied=pricing.free_delivery_applied,
            meets_minimum_order=meets_minimum,
            can_checkout=not blockers and meets_minimum and bool(cart_read.items),
        )

    def get_cart(self, *, principal: AuthenticatedPrincipal) -> CartRead:
        user_id = self._customer_id(principal)
        self._validate_customer(user_id)
        return self._project(self.uow.carts.get_active(user_id))

    def _audit(self, *, user_id: int, cart: Cart, action: str, count: int) -> None:
        # Summaries only: no customer profile, price, or submitted payload data.
        self.uow.audit_logs.add(
            AuditLog(
                actor_user_id=user_id,
                action=action,
                entity_type="cart",
                entity_id=str(cart.id),
                after_data={"line_count": count},
            )
        )

    def _finish_write(self, cart: Cart) -> CartRead:
        self.uow.flush()
        result = self._project(cart)
        self.uow.commit()
        return result

    def set_item(
        self,
        *,
        principal: AuthenticatedPrincipal,
        variant_id: int,
        payload: CartItemUpsertRequest,
    ) -> CartRead:
        user_id = self._customer_id(principal)
        with rollback_on_error(self.uow):
            # Serialize initial creation and subsequent item mutations through the
            # persisted customer row. The partial unique cart index is a second guard.
            self._validate_customer(user_id, lock=True)
            variant = self.uow.carts.get_variant(variant_id)
            if variant is None:
                raise ResourceNotFoundError("Product variant")
            if not self._purchasable(variant):
                raise BusinessConflictError("This product variant is not available for purchase.")
            quantity = payload.quantity
            if not variant.allow_fractional_quantity and quantity != quantity.to_integral_value():
                raise BusinessConflictError("This variant requires a whole-number quantity.")
            cart = self.uow.carts.get_active(user_id, for_update=True)
            if cart is None:
                cart = self.uow.carts.create(user_id)
            line = next((i for i in cart.items if i.variant_id == variant_id), None)
            changed = line is None or Decimal(line.quantity) != quantity
            if line is None:
                self.uow.carts.add_line(cart, variant, quantity)
            elif changed:
                self.uow.carts.set_quantity(line, quantity)
                line.updated_at = datetime.now(UTC)
            if changed:
                cart.updated_at = datetime.now(UTC)
                self._audit(
                    user_id=user_id, cart=cart, action="cart.item.set", count=len(cart.items)
                )
            return self._finish_write(cart)

    def delete_item(self, *, principal: AuthenticatedPrincipal, variant_id: int) -> CartRead:
        user_id = self._customer_id(principal)
        with rollback_on_error(self.uow):
            self._validate_customer(user_id, lock=True)
            cart = self.uow.carts.get_active(user_id, for_update=True)
            if cart is None:
                return self._project(None)
            line = next((i for i in cart.items if i.variant_id == variant_id), None)
            if line is not None:
                self.uow.carts.remove_line(cart, line)
                cart.updated_at = datetime.now(UTC)
                self._audit(
                    user_id=user_id, cart=cart, action="cart.item.remove", count=len(cart.items)
                )
                return self._finish_write(cart)
            return self._project(cart)

    def clear_cart(self, *, principal: AuthenticatedPrincipal) -> CartRead:
        user_id = self._customer_id(principal)
        with rollback_on_error(self.uow):
            self._validate_customer(user_id, lock=True)
            cart = self.uow.carts.get_active(user_id, for_update=True)
            if cart is None:
                return self._project(None)
            if cart.items:
                self.uow.carts.clear(cart)
                cart.updated_at = datetime.now(UTC)
                self._audit(user_id=user_id, cart=cart, action="cart.clear", count=0)
                return self._finish_write(cart)
            return self._project(cart)
