"""Batch inventory reads, writes, and transaction-safe reservation allocations."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.inventory import InventoryBatch, InventoryReservation


class InventoryWriteRepository:
    """All batch, movement and status writes share one Unit-of-Work session."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def lock_variant(self, variant_id: int):
        from app.models.catalog import ProductVariant

        return self.session.scalar(
            select(ProductVariant)
            .where(ProductVariant.id == variant_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    def db_today(self):
        return self.session.scalar(select(func.current_date()))

    def db_now(self):
        return self.session.scalar(select(func.now()))

    def get_conflicting_batch_code(self, variant_id: int, batch_code: str):
        # The legacy database index is case sensitive; detect old mixed-case values
        # while serialized by the locked parent variant row.
        return self.session.scalar(
            select(InventoryBatch).where(
                InventoryBatch.variant_id == variant_id,
                func.upper(func.btrim(InventoryBatch.batch_code)) == batch_code,
            )
        )

    def find_batch_variant_id(self, batch_id: int) -> int | None:
        # Lookup only: parent variant must be locked before the batch.
        return self.session.scalar(
            select(InventoryBatch.variant_id).where(InventoryBatch.id == batch_id)
        )

    def lock_batch(self, batch_id: int) -> InventoryBatch | None:
        return self.session.scalar(
            select(InventoryBatch)
            .where(InventoryBatch.id == batch_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    def active_reserved_quantity(self, batch_id: int):
        # Include stale 'reserved' rows until Part 9.4 closes them; never
        # silently ignore holds merely because expires_at has passed.
        return self.session.scalar(
            select(func.coalesce(func.sum(InventoryReservation.reserved_quantity), 0)).where(
                InventoryReservation.batch_id == batch_id,
                InventoryReservation.status == "reserved",
            )
        )

    def get_operation(self, actor_id: int, operation_type: str, key: str):
        from app.models.inventory import InventoryOperationRequest

        return self.session.scalar(
            select(InventoryOperationRequest).where(
                InventoryOperationRequest.actor_user_id == actor_id,
                InventoryOperationRequest.operation_type == operation_type,
                InventoryOperationRequest.idempotency_key == key,
            )
        )

    def add_batch(self, batch: InventoryBatch) -> None:
        self.session.add(batch)

    def add_movement(self, movement):
        self.session.add(movement)

    def add_operation(self, operation):
        self.session.add(operation)


class InventoryAllocationRepository:
    """Order-linked FEFO reads and write helpers; caller controls the transaction.

    Locking convention for order-item operations: order -> variant -> batches
    (ascending batch ID for multi-batch operations) -> reservation rows.
    All batch stock writers serialize on the parent variant first.
    """

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_item(self, order_item_id: int):
        from app.models.commerce import OrderItem

        return self.session.get(OrderItem, order_item_id)

    def lock_order(self, order_id: int):
        from app.models.commerce import Order

        return self.session.scalar(
            select(Order)
            .where(Order.id == order_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    def candidate_batch_ids(self, variant_id: int) -> list[int]:
        # FEFO order is expiry ASC (dated batches first), then batch PK ASC.
        return list(
            self.session.scalars(
                select(InventoryBatch.id)
                .where(InventoryBatch.variant_id == variant_id)
                .order_by(InventoryBatch.expiry_date.asc().nullslast(), InventoryBatch.id.asc())
            ).all()
        )

    def item_reservations(
        self, order_item_id: int, *, lock: bool = False
    ) -> list[InventoryReservation]:
        statement = (
            select(InventoryReservation)
            .where(InventoryReservation.order_item_id == order_item_id)
            .order_by(InventoryReservation.batch_id, InventoryReservation.id)
        )
        if lock:
            statement = statement.with_for_update().execution_options(populate_existing=True)
        return list(self.session.scalars(statement).all())

    def lock_item_reservations(self, order_item_id: int) -> list[InventoryReservation]:
        return self.item_reservations(order_item_id, lock=True)

    def item_allocations(self, order_item_id: int):
        from app.models.inventory import OrderItemBatch

        return list(
            self.session.scalars(
                select(OrderItemBatch).where(OrderItemBatch.order_item_id == order_item_id)
            ).all()
        )

    def due_reservation_candidates(self, now, limit: int) -> list[int]:
        """Find due *order items*, not individual holds, without taking locks.

        A single order item may span multiple FEFO batches. The expiry worker
        must lock and recheck the complete item before changing any row; a
        truncated page of individual holds would otherwise leave mixed states.
        Only groups with *every active hold due* are selected, preventing a
        partially due group from repeatedly starving eligible items.
        ``limit`` bounds the number of order items considered, not hold rows.
        """
        return list(
            self.session.scalars(
                select(InventoryReservation.order_item_id)
                .where(InventoryReservation.status == "reserved")
                .group_by(InventoryReservation.order_item_id)
                .having(func.max(InventoryReservation.expires_at) <= now)
                .order_by(
                    func.min(InventoryReservation.expires_at), InventoryReservation.order_item_id
                )
                .limit(limit)
            ).all()
        )

    def add(self, obj) -> None:
        self.session.add(obj)
