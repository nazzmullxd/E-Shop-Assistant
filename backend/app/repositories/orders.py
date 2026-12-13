"""Order query and locking repositories with explicit ownership filters."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.catalog import Category, Product
from app.models.commerce import CheckoutRequest, Order
from app.models.delivery import DeliveryZone
from app.repositories.base import BaseRepository


class OrderRepository(BaseRepository[Order]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, Order)

    @staticmethod
    def _detail_options():
        return (selectinload(Order.items), selectinload(Order.status_history))

    def _get_detail(self, *filters, lock: bool = False) -> Order | None:
        statement = select(Order).where(*filters).options(*self._detail_options())
        if lock:
            statement = statement.with_for_update().execution_options(populate_existing=True)
        return self.session.scalar(statement)

    def get_for_customer(self, *, order_id: int, customer_id: int) -> Order | None:
        return self._get_detail(Order.id == order_id, Order.customer_id == customer_id)

    def get_for_customer_by_order_number(
        self,
        *,
        order_number: str,
        customer_id: int,
    ) -> Order | None:
        """Look up an order number only inside the authenticated customer's records."""
        return self._get_detail(
            Order.order_number == order_number.strip().upper(),
            Order.customer_id == customer_id,
        )

    def get_for_customer_for_update(self, *, order_id: int, customer_id: int) -> Order | None:
        return self._get_detail(Order.id == order_id, Order.customer_id == customer_id, lock=True)

    def get_for_manager(self, *, order_id: int) -> Order | None:
        return self._get_detail(Order.id == order_id)

    def get_for_update(self, *, order_id: int) -> Order | None:
        return self._get_detail(Order.id == order_id, lock=True)

    def list_for_customer(
        self,
        *,
        customer_id: int,
        limit: int = 20,
        offset: int = 0,
    ) -> list[Order]:
        statement = (
            select(Order)
            .where(Order.customer_id == customer_id)
            .options(selectinload(Order.items))
            .order_by(Order.created_at.desc(), Order.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(self.session.scalars(statement).all())

    def count_for_customer(self, *, customer_id: int) -> int:
        return int(
            self.session.scalar(
                select(func.count()).select_from(Order).where(Order.customer_id == customer_id)
            )
            or 0
        )

    def list_for_manager(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        status: str | None = None,
    ) -> tuple[list[Order], int]:
        filters = []
        if status is not None:
            filters.append(Order.status == status)
        statement = (
            select(Order)
            .where(*filters)
            .options(selectinload(Order.items))
            .order_by(Order.created_at.desc(), Order.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return self._page(statement, *filters)

    def pending_expiry_candidates(self, *, created_before: datetime, limit: int) -> list[int]:
        """Lock a bounded page of stale pending orders, skipping other workers."""
        statement = (
            select(Order.id)
            .where(
                Order.status == "pending",
                Order.payment_method == "cod",
                Order.created_at <= created_before,
            )
            .order_by(Order.created_at.asc(), Order.id.asc())
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        return list(self.session.scalars(statement).all())

    def list_for_delivery_queue(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Order], int]:
        """Return only packed or dispatched orders awaiting delivery operations."""
        filters = (Order.status.in_(("packed", "out_for_delivery")),)
        statement = (
            select(Order)
            .where(*filters)
            .order_by(Order.updated_at.asc(), Order.created_at.asc(), Order.id.asc())
            .offset(offset)
            .limit(limit)
        )
        return self._page(statement, *filters)

    def _page(self, statement, *filters) -> tuple[list[Order], int]:
        rows = list(self.session.scalars(statement).all())
        total = int(
            self.session.scalar(select(func.count()).select_from(Order).where(*filters)) or 0
        )
        return rows, total

    def get_request(self, *, customer_id: int, key: str) -> CheckoutRequest | None:
        return self.session.scalar(
            select(CheckoutRequest).where(
                CheckoutRequest.customer_id == customer_id,
                CheckoutRequest.idempotency_key == key,
            )
        )

    def lock_delivery_zone(self, zone_id: int) -> DeliveryZone | None:
        return self.session.scalar(
            select(DeliveryZone)
            .where(DeliveryZone.id == zone_id, DeliveryZone.is_active.is_(True))
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    def lock_category(self, category_id: int) -> Category | None:
        return self.session.scalar(
            select(Category)
            .where(Category.id == category_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    def lock_product(self, product_id: int) -> Product | None:
        return self.session.scalar(
            select(Product)
            .where(Product.id == product_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    def add_receipt(self, receipt: CheckoutRequest) -> None:
        self.session.add(receipt)
