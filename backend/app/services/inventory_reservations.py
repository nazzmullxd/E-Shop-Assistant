"""Internal order-item reservations and FEFO allocation primitives.

No customer/staff HTTP routes: trusted checkout and order-state services invoke this
with a shared SqlAlchemyUnitOfWork and must commit once for the *entire* order.
Reservation creation and release do not physically change batch quantity; only
consumption appends order-linked sale movements and durable allocations.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.errors import BusinessConflictError, ResourceNotFoundError
from app.models.audit import AuditLog
from app.models.inventory import InventoryMovement, InventoryReservation, OrderItemBatch
from app.schemas.inventory_contracts import (
    ReservationCloseCommand,
    StockReservationCommand,
)
from app.services.inventory_common import check_quantity_unit


@dataclass(frozen=True)
class ReservationOutcome:
    order_item_id: int
    reservations: tuple[InventoryReservation, ...]
    changed: bool


@dataclass(frozen=True)
class ConsumptionOutcome:
    order_item_id: int
    reservations: tuple[InventoryReservation, ...]
    movements: tuple[InventoryMovement, ...]
    allocations: tuple[OrderItemBatch, ...]
    changed: bool


class InventoryReservationService:
    """Stages transaction-safe operations; intentionally never commits or rolls back.

    The caller must roll back on *any* failure, and commit after all cart/order,
    payment and inventory effects succeed. This is required for atomic checkout.
    Do not call these methods from a public route without authorization.
    """

    def __init__(self, uow: SqlAlchemyUnitOfWork):
        self.uow = uow
        self.repo = uow.inventory_allocations
        self.writes = uow.inventory_writes

    def _item_context(self, order_item_id: int):
        # Database session uses autoflush=False. Persist any pending order-state
        # change within the same transaction before refreshing its locked row.
        self.uow.flush()
        item = self.repo.get_item(order_item_id)
        if item is None:
            raise ResourceNotFoundError("Order item")
        order = self.repo.lock_order(item.order_id)
        if order is None:
            raise ResourceNotFoundError("Order")
        # SQL order row serializes multiple operations on one order/item.
        item = self.repo.get_item(order_item_id)
        if item is None or item.order_id != order.id or item.variant_id is None:
            raise BusinessConflictError("Order item has no valid inventory variant.")
        variant = self.writes.lock_variant(item.variant_id)
        if variant is None:
            raise ResourceNotFoundError("Product variant")
        return item, order, variant

    def _lock_batches(self, batch_ids: list[int], variant_id: int):
        """Use ascending batch PK for lock ordering (FEFO applies to *selection*)."""
        batches = {}
        for batch_id in sorted(set(batch_ids)):
            batch = self.writes.lock_batch(batch_id)
            if batch is None or batch.variant_id != variant_id:
                raise BusinessConflictError("Inventory batch was changed or removed.")
            batches[batch.id] = batch
        return batches

    def _held(self, batch) -> Decimal:
        held = Decimal(str(self.writes.active_reserved_quantity(batch.id)))
        if held < 0 or held > Decimal(batch.remaining_quantity):
            raise BusinessConflictError("Stock/hold imbalance requires reconciliation.")
        return held

    def _check_sellable(self, batch, *, today, variant) -> bool:
        return (
            batch.status == "available"
            and batch.remaining_quantity > 0
            and (batch.expiry_date is None or batch.expiry_date >= today)
            and (not variant.product.requires_expiry_tracking or batch.expiry_date is not None)
        )

    def _audit(self, action: str, order_item_id: int, *, order_id: int, count: int):
        # No personal/address/payment information, reasons or request bodies in audit.
        self.uow.audit_logs.add(
            AuditLog(
                actor_user_id=None,
                entity_type="order_item",
                entity_id=str(order_item_id),
                action=action,
                before_data=None,
                after_data={
                    "order_id": order_id,
                    "order_item_id": order_item_id,
                    "reservation_count": count,
                },
            )
        )

    def reserve(self, command: StockReservationCommand) -> ReservationOutcome:
        item, order, variant = self._item_context(command.order_item_id)
        if order.status != "pending":
            raise BusinessConflictError("Stock reservation is only allowed for pending orders.")
        if not variant.is_active or not variant.product.is_active:
            raise BusinessConflictError("Product variant is unavailable for reservation.")
        quantity = Decimal(command.quantity)
        check_quantity_unit(quantity, variant.allow_fractional_quantity)
        if quantity != Decimal(item.quantity):
            raise BusinessConflictError(
                "Reservation must match the order item's immutable quantity."
            )
        now = self.writes.db_now()
        today = self.writes.db_today()
        if command.expires_at <= now:
            raise BusinessConflictError("Stock reservation expiry must be in the future.")

        # Replays must never create additional holds, even if a prior hold expired.
        prior = self.repo.item_reservations(item.id)
        if prior:
            self._lock_batches([r.batch_id for r in prior], variant.id)
            locked = self.repo.lock_item_reservations(item.id)
            if (
                all(
                    r.status == "reserved"
                    and r.expires_at == command.expires_at
                    and r.expires_at > now
                    for r in locked
                )
                and sum((Decimal(r.reserved_quantity) for r in locked), Decimal(0)) == quantity
            ):
                return ReservationOutcome(item.id, tuple(locked), False)
            raise BusinessConflictError(
                "Order item already has a reservation lifecycle; cannot reserve twice."
            )
        if self.repo.item_allocations(item.id):
            raise BusinessConflictError("Order item has already consumed inventory.")

        remaining = quantity
        plan: list[tuple[object, Decimal]] = []
        # Selection = FEFO expiry then ID; lock all candidate batches in ascending
        # ID first to avoid deadlocks with other multi-batch inventory operations.
        candidate_ids = self.repo.candidate_batch_ids(variant.id)
        batches = self._lock_batches(candidate_ids, variant.id)
        for batch_id in candidate_ids:
            batch = batches[batch_id]
            if not self._check_sellable(batch, today=today, variant=variant):
                continue
            free = Decimal(batch.remaining_quantity) - self._held(batch)
            if free <= 0:
                continue
            selected = min(free, remaining)
            plan.append((batch, selected))
            remaining -= selected
            if remaining == 0:
                break
        if remaining != 0:
            raise BusinessConflictError(
                "Not enough unreserved, sellable stock to reserve the order item."
            )

        results = []
        for batch, selected in plan:
            hold = InventoryReservation(
                order_item_id=item.id,
                variant_id=variant.id,
                batch_id=batch.id,
                reserved_quantity=selected,
                status="reserved",
                expires_at=command.expires_at,
            )
            self.repo.add(hold)
            results.append(hold)
        self.uow.flush()
        self._audit("inventory.reservation.created", item.id, order_id=order.id, count=len(results))
        return ReservationOutcome(item.id, tuple(results), True)

    def _load_for_transition(self, order_item_id: int):
        item, order, variant = self._item_context(order_item_id)
        preliminary = self.repo.item_reservations(item.id)
        if not preliminary:
            raise ResourceNotFoundError("Inventory reservations")
        batches = self._lock_batches([r.batch_id for r in preliminary], variant.id)
        reservations = self.repo.lock_item_reservations(item.id)
        if len(reservations) != len(preliminary) or {r.id for r in reservations} != {
            r.id for r in preliminary
        }:
            raise BusinessConflictError("Reservation set changed during the operation.")
        return item, order, variant, batches, reservations

    def consume_order_item(self, order_item_id: int) -> ConsumptionOutcome:
        item, order, variant, batches, rows = self._load_for_transition(order_item_id)
        if all(r.status == "consumed" for r in rows):
            # Never deduct again. Allocations and movements were persisted on first consume.
            return ConsumptionOutcome(
                item.id, tuple(rows), (), tuple(self.repo.item_allocations(item.id)), False
            )
        if any(r.status != "reserved" for r in rows):
            raise BusinessConflictError("Order item reservations are not all active.")
        if order.status not in ("confirmed", "processing", "packed", "out_for_delivery"):
            raise BusinessConflictError("Order must be confirmed before consuming reserved stock.")
        now = self.writes.db_now()
        today = self.writes.db_today()
        if self.repo.item_allocations(item.id):
            raise BusinessConflictError("Order item already has physical batch allocations.")
        if sum((Decimal(r.reserved_quantity) for r in rows), Decimal(0)) != Decimal(item.quantity):
            raise BusinessConflictError("Reserved quantity does not match ordered quantity.")
        # Validate all allocations before making any physical deduction.
        for r in rows:
            batch = batches[r.batch_id]
            if r.expires_at <= now or not self._check_sellable(batch, today=today, variant=variant):
                raise BusinessConflictError(
                    "One or more reservations expired or became unsellable."
                )
            if self._held(batch) < Decimal(r.reserved_quantity):
                raise BusinessConflictError("Reservation stock cannot be reconciled.")

        movements: list[InventoryMovement] = []
        allocations: list[OrderItemBatch] = []
        for r in rows:
            batch = batches[r.batch_id]
            amount = Decimal(r.reserved_quantity)
            batch.remaining_quantity = Decimal(batch.remaining_quantity) - amount
            self._mark_closed((r,), "consumed", now)
            movement = InventoryMovement(
                variant_id=variant.id,
                batch_id=batch.id,
                movement_type="sale",
                quantity_delta=-amount,
                quantity_after=batch.remaining_quantity,
                order_id=order.id,
                order_item_id=item.id,
            )
            allocation = OrderItemBatch(
                order_item_id=item.id,
                variant_id=variant.id,
                batch_id=batch.id,
                allocated_quantity=amount,
            )
            self.repo.add(movement)
            self.repo.add(allocation)
            movements.append(movement)
            allocations.append(allocation)
        self.uow.flush()
        self._audit("inventory.reservation.consumed", item.id, order_id=order.id, count=len(rows))
        return ConsumptionOutcome(item.id, tuple(rows), tuple(movements), tuple(allocations), True)

    def release_order_item(self, order_item_id: int) -> ReservationOutcome:
        return self._close_hold_group(order_item_id, "released")

    def expire_order_item(self, order_item_id: int) -> ReservationOutcome:
        """Expire every FEFO hold for one order item under the normal lock order."""
        return self._close_hold_group(order_item_id, "expired")

    def _close_hold_group(self, order_item_id: int, status: str) -> ReservationOutcome:
        item, order, _, _, rows = self._load_for_transition(order_item_id)
        if all(r.status == status for r in rows):
            return ReservationOutcome(item.id, tuple(rows), False)
        if any(r.status != "reserved" for r in rows):
            raise BusinessConflictError(
                "Cannot release an already-consumed or mixed-state reservation set."
                if status == "released"
                else "Cannot expire mixed-state reservations."
            )
        if status == "released" and order.status == "delivered":
            raise BusinessConflictError("Delivered order reservations cannot be released.")
        now = self.writes.db_now()
        if status == "expired" and any(r.expires_at > now for r in rows):
            raise BusinessConflictError("Cannot expire a reservation before its deadline.")
        self._mark_closed(rows, status, now)
        self.uow.flush()
        self._audit(f"inventory.reservation.{status}", item.id, order_id=order.id, count=len(rows))
        return ReservationOutcome(item.id, tuple(rows), True)

    @staticmethod
    def _mark_closed(rows, status: str, now) -> None:
        for row in rows:
            row.status = status
            row.closed_at = row.updated_at = now

    def close(self, command: ReservationCloseCommand):
        """Resolve the reservation's entire order-item atomically, never half an item."""
        row = self.repo.session.get(InventoryReservation, command.reservation_id)
        if row is None:
            raise ResourceNotFoundError("Inventory reservation")
        if command.action == "consumed":
            return self.consume_order_item(row.order_item_id)
        if command.action == "released":
            return self.release_order_item(row.order_item_id)
        return self.expire_order_item(row.order_item_id)

    def expire_due(self, *, limit: int = 100) -> int:
        """Expire whole order-item reservation groups; caller owns the commit.

        ``limit`` bounds order items inspected. The returned count is the
        number of reservation *rows* closed and can exceed ``limit`` for FEFO
        split items. Lock order matches checkout: order -> variant -> batches
        (ascending ID) -> reservation rows. This prevents an expiry sweep from
        racing consumption into a mixed-status order item.
        """
        if not 1 <= limit <= 1000:
            raise ValueError("Expiry batch size must be between 1 and 1000.")
        now = self.writes.db_now()
        candidate_item_ids = self.repo.due_reservation_candidates(now, limit)
        closed = 0
        for order_item_id in candidate_item_ids:
            # Candidate reads are non-locking; always recheck the WHOLE item
            # after acquiring the same locks as consume/release.
            item, order, variant, batches, rows = self._load_for_transition(order_item_id)
            if all(r.status != "reserved" for r in rows):
                continue  # another checkout/worker finished this item
            if any(r.status != "reserved" for r in rows):
                raise BusinessConflictError(
                    "Mixed reservation states require reconciliation before expiry."
                )
            if any(r.expires_at > now for r in rows):
                continue  # do not partially expire a split order item
            self._mark_closed(rows, "expired", now)
            closed += len(rows)
        if closed:
            self.uow.flush()
            self.uow.audit_logs.add(
                AuditLog(
                    actor_user_id=None,
                    entity_type="inventory_reservation",
                    entity_id="0",
                    action="inventory.reservation.expiry_sweep",
                    before_data=None,
                    after_data={"expired_count": closed},
                )
            )
        return closed
