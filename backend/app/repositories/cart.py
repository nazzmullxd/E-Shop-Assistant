"""Customer-owned active cart persistence; caller supplies authenticated user ID only."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.catalog import Product, ProductVariant
from app.models.commerce import Cart, CartItem
from app.models.views import VariantInventoryAvailability


class CartRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    @staticmethod
    def _items_option():
        return (
            selectinload(Cart.items)
            .selectinload(CartItem.variant)
            .selectinload(ProductVariant.product)
            .selectinload(Product.category)
        )

    def get_active(self, user_id: int, *, for_update: bool = False) -> Cart | None:
        statement = (
            select(Cart)
            .where(Cart.user_id == user_id, Cart.status == "active")
            .options(self._items_option())
        )
        if for_update:
            statement = statement.with_for_update(of=Cart).execution_options(populate_existing=True)
        return self.session.scalar(statement)

    def get_variant(self, variant_id: int) -> ProductVariant | None:
        return self.session.scalar(
            select(ProductVariant)
            .where(ProductVariant.id == variant_id)
            .options(selectinload(ProductVariant.product).selectinload(Product.category))
        )

    def get_available_quantities(self, variant_ids: list[int]) -> dict[int, Decimal]:
        if not variant_ids:
            return {}
        statement = select(
            VariantInventoryAvailability.variant_id,
            VariantInventoryAvailability.available_quantity,
        ).where(VariantInventoryAvailability.variant_id.in_(variant_ids))
        return {
            int(variant_id): Decimal(quantity)
            for variant_id, quantity in self.session.execute(statement)
        }

    def create(self, user_id: int) -> Cart:
        cart = Cart(user_id=user_id, status="active", items=[])
        self.session.add(cart)
        self.session.flush()
        return cart

    def add_line(self, cart: Cart, variant: ProductVariant, quantity: Decimal) -> CartItem:
        line = CartItem(variant_id=variant.id, variant=variant, quantity=quantity)
        cart.items.append(line)
        self.session.flush()
        return line

    def set_quantity(self, line: CartItem, quantity: Decimal) -> None:
        line.quantity = quantity
        self.session.flush()

    def remove_line(self, cart: Cart, line: CartItem) -> None:
        cart.items.remove(line)  # delete-orphan is configured on the cart relationship
        self.session.flush()

    def clear(self, cart: Cart) -> None:
        cart.items.clear()
        self.session.flush()
