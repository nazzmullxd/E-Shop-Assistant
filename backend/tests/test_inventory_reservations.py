"""Offline contracts for transaction-scoped FEFO reserve/consume/release/expiry."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.errors import AppError
from app.models.inventory import InventoryMovement, InventoryReservation, OrderItemBatch
from app.schemas.inventory_contracts import ReservationCloseCommand, StockReservationCommand
from app.services.inventory_reservations import InventoryReservationService

NOW = datetime(2026, 11, 19, 12, tzinfo=UTC)
DATE = NOW.date()
EXPIRY = NOW + timedelta(minutes=30)


def batch(id: int, qty="10", expiry=date(2026, 12, 31), status="available", variant_id=8):
    return SimpleNamespace(
        id=id,
        variant_id=variant_id,
        status=status,
        expiry_date=expiry,
        remaining_quantity=Decimal(qty),
    )


class FakeAllocationRepo:
    def __init__(self, uow):
        self.uow = uow
        self.rows = []
        self.allocations = []
        self.movements = []
        self.actions = uow.actions
        self.session = SimpleNamespace(
            get=lambda table, ident: next((r for r in self.rows if r.id == ident), None)
        )

    def get_item(self, item_id):
        self.actions.append("item_read")
        return self.uow.item if item_id == 51 else self.uow.extra_items.get(item_id)

    def lock_order(self, order_id):
        self.actions.append("order_lock")
        return self.uow.order if order_id == self.uow.order.id else None

    def candidate_batch_ids(self, variant_id):
        self.actions.append("fefo_read")
        return [
            b.id
            for b in sorted(
                self.uow.batches.values(),
                key=lambda b: (b.expiry_date is None, b.expiry_date or date.max, b.id),
            )
            if b.variant_id == variant_id
        ]

    def item_reservations(self, item_id):
        self.actions.append("reservation_read")
        return sorted(
            (r for r in self.rows if r.order_item_id == item_id), key=lambda r: (r.batch_id, r.id)
        )

    def lock_item_reservations(self, item_id):
        self.actions.append("reservation_lock")
        return self.item_reservations(item_id)

    def item_allocations(self, item_id):
        return [a for a in self.allocations if a.order_item_id == item_id]

    def due_reservation_candidates(self, now, limit):
        active = {}
        for r in self.rows:
            if r.status == "reserved":
                active.setdefault(r.order_item_id, []).append(r.expires_at)
        due = sorted(
            (min(times), item_id) for item_id, times in active.items() if max(times) <= now
        )
        return [item_id for _, item_id in due[:limit]]

    def lock_reservation(self, ident):
        self.actions.append("reservation_lock")
        return next((r for r in self.rows if r.id == ident), None)

    def add(self, obj):
        if isinstance(obj, InventoryReservation):
            obj.id = len(self.rows) + 1
            self.rows.append(obj)
        elif isinstance(obj, InventoryMovement):
            obj.id = len(self.movements) + 1
            self.movements.append(obj)
        elif isinstance(obj, OrderItemBatch):
            obj.id = len(self.allocations) + 1
            self.allocations.append(obj)
        else:
            raise AssertionError(type(obj))


class FakeWriteRepo:
    def __init__(self, uow):
        self.uow = uow
        self.actions = uow.actions

    def db_now(self):
        return self.uow.now

    def db_today(self):
        return self.uow.today

    def lock_variant(self, variant_id):
        self.actions.append("variant_lock")
        return self.uow.variant if variant_id == self.uow.variant.id else None

    def lock_batch(self, batch_id):
        self.actions.append(f"batch_lock:{batch_id}")
        return self.uow.batches.get(batch_id)

    def active_reserved_quantity(self, batch_id):
        self.actions.append("hold_sum")
        return sum(
            (
                Decimal(r.reserved_quantity)
                for r in self.uow.inventory_allocations.rows
                if r.batch_id == batch_id and r.status == "reserved"
            ),
            Decimal(0),
        )


class FakeUOW:
    def __init__(self, quantity="12", batches=None):
        self.order = SimpleNamespace(id=31, status="pending")
        self.item = SimpleNamespace(id=51, order_id=31, variant_id=8, quantity=Decimal(quantity))
        self.extra_items = {}
        self.variant = SimpleNamespace(
            id=8,
            is_active=True,
            allow_fractional_quantity=False,
            product=SimpleNamespace(is_active=True, requires_expiry_tracking=False),
        )
        self.batches = {
            b.id: b
            for b in (
                batches
                if batches is not None
                else [batch(70, "8", date(2026, 12, 21)), batch(71, "8", date(2026, 12, 25))]
            )
        }
        self.actions = []
        self.inventory_allocations = FakeAllocationRepo(self)
        self.inventory_writes = FakeWriteRepo(self)
        self.audits = []
        self.audit_logs = SimpleNamespace(add=self.audits.append)
        self.now = NOW
        self.today = DATE
        self.flushes = 0
        self.commits = 0
        self.rollbacks = 0

    def flush(self):
        self.flushes += 1

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def reserve(uow, qty="12", expiry=EXPIRY):
    return InventoryReservationService(uow).reserve(
        StockReservationCommand(order_item_id=51, quantity=qty, expires_at=expiry)
    )


def conflict(fn, status=409):
    with pytest.raises(AppError) as exc:
        fn()
    assert exc.value.status_code == status


def test_fefo_prefers_earliest_dated_batch_over_id_and_null_expiry():
    u = FakeUOW(
        "7",
        [
            batch(10, "4", date(2026, 12, 30)),
            batch(90, "2", date(2026, 12, 1)),
            batch(2, "10", None),
            batch(8, "3", date(2026, 12, 30)),
        ],
    )
    out = reserve(u, "7")
    assert [(r.batch_id, r.reserved_quantity) for r in out.reservations] == [
        (90, Decimal("2")),
        (8, Decimal("3")),
        (10, Decimal("2")),
    ]
    locks = [x for x in u.actions if x.startswith("batch_lock:")]
    assert locks == ["batch_lock:2", "batch_lock:8", "batch_lock:10", "batch_lock:90"]
    assert u.actions.index("variant_lock") < u.actions.index("batch_lock:2")
    assert u.batches[90].remaining_quantity == 2
    assert not u.inventory_allocations.movements and not u.inventory_allocations.allocations
    assert u.commits == 0
    assert len(u.audits) == 1


def test_fefo_ties_sorted_by_batch_id():
    u = FakeUOW("3", [batch(20, "1"), batch(8, "2"), batch(11, "3")])
    assert [(r.batch_id, r.reserved_quantity) for r in reserve(u, "3").reservations] == [
        (8, Decimal(2)),
        (11, Decimal(1)),
    ]


def test_reservation_replay_same_expiry_does_not_duplicate():
    u = FakeUOW()
    first = reserve(u)
    repeat = reserve(u)
    assert first.changed and not repeat.changed
    assert len(u.inventory_allocations.rows) == 2
    assert len(u.audits) == 1
    assert u.commits == 0


def test_reservation_retry_with_new_expiry_conflicts():
    u = FakeUOW()
    reserve(u)
    conflict(lambda: reserve(u, expiry=EXPIRY + timedelta(minutes=1)))
    assert len(u.inventory_allocations.rows) == 2


def test_reservation_duplicate_quantity_conflict_against_immutable_item():
    u = FakeUOW()
    conflict(lambda: reserve(u, "11"))
    assert not u.inventory_allocations.rows


@pytest.mark.parametrize("state", ["confirmed", "processing", "packed", "cancelled", "delivered"])
def test_reservation_rejects_nonpending_order(state):
    u = FakeUOW()
    u.order.status = state
    conflict(lambda: reserve(u))


@pytest.mark.parametrize("field", ["product", "variant"])
def test_reservation_rejects_inactive_product_or_variant(field):
    u = FakeUOW()
    if field == "variant":
        u.variant.is_active = False
    else:
        u.variant.product.is_active = False
    conflict(lambda: reserve(u))


@pytest.mark.parametrize("expiry", [NOW, NOW - timedelta(seconds=1)])
def test_reject_expiry_not_in_future(expiry):
    u = FakeUOW()
    conflict(lambda: reserve(u, expiry=expiry))


def test_not_enough_free_stock_does_not_create_partial_holds():
    u = FakeUOW("30")
    conflict(lambda: reserve(u, "30"))
    assert not u.inventory_allocations.rows
    assert not u.audits
    assert not u.inventory_allocations.movements


def test_existing_active_holds_reduce_free_capacity():
    u = FakeUOW("11")
    old = InventoryReservation(
        order_item_id=101,
        variant_id=8,
        batch_id=70,
        reserved_quantity=Decimal("5"),
        expires_at=EXPIRY,
        status="reserved",
    )
    u.inventory_allocations.add(old)
    reserve(u, "11")
    assert [(r.batch_id, r.reserved_quantity) for r in u.inventory_allocations.rows[1:]] == [
        (70, Decimal(3)),
        (71, Decimal(8)),
    ]
    assert old.reserved_quantity == 5


def test_past_due_holds_still_count_until_expiry_worker_closes():
    u = FakeUOW("8", [batch(70, "8")])
    old = InventoryReservation(
        order_item_id=101,
        variant_id=8,
        batch_id=70,
        reserved_quantity=Decimal("5"),
        expires_at=NOW - timedelta(minutes=1),
        status="reserved",
    )
    u.inventory_allocations.add(old)
    u.extra_items[101] = SimpleNamespace(id=101, order_id=31, variant_id=8, quantity=Decimal("5"))
    conflict(lambda: reserve(u, "8"))
    assert InventoryReservationService(u).expire_due() == 1
    assert old.status == "expired" and old.closed_at == NOW
    assert not u.inventory_allocations.movements
    assert reserve(u, "8").changed


@pytest.mark.parametrize("status", ["quarantined", "expired", "closed"])
def test_unsellable_batches_are_ignored(status):
    u = FakeUOW("3", [batch(70, "10", status=status), batch(71, "3")])
    assert [r.batch_id for r in reserve(u, "3").reservations] == [71]


def test_already_expired_date_ignored():
    u = FakeUOW("3", [batch(70, "10", date(2026, 11, 18)), batch(71, "3")])
    assert [r.batch_id for r in reserve(u, "3").reservations] == [71]


def test_expiry_required_product_rejects_undated_lot():
    u = FakeUOW("3", [batch(70, "10", None)])
    u.variant.product.requires_expiry_tracking = True
    conflict(lambda: reserve(u, "3"))


def test_whole_only_variant_rejects_fractional():
    u = FakeUOW("1.25")
    conflict(lambda: reserve(u, "1.25"), 422)


def test_fractional_variant_allows_thousandth():
    u = FakeUOW("1.125")
    u.variant.allow_fractional_quantity = True
    assert reserve(u, "1.125").reservations[0].reserved_quantity == Decimal("1.125")


def test_overreserved_batch_is_reconciliation_error():
    u = FakeUOW("1", [batch(70, "1")])
    u.inventory_allocations.add(
        InventoryReservation(
            order_item_id=999,
            variant_id=8,
            batch_id=70,
            reserved_quantity=Decimal("2"),
            expires_at=EXPIRY,
            status="reserved",
        )
    )
    conflict(lambda: reserve(u, "1"))


def test_consume_requires_confirmed_order():
    u = FakeUOW()
    reserve(u)
    conflict(lambda: InventoryReservationService(u).consume_order_item(51))
    assert u.batches[70].remaining_quantity == 8


@pytest.mark.parametrize("status", ["confirmed", "processing", "packed", "out_for_delivery"])
def test_consume_physically_deducts_writes_sale_ledger_and_allocation_once(status):
    u = FakeUOW()
    reserve(u)
    u.order.status = status
    first = InventoryReservationService(u).consume_order_item(51)
    assert first.changed and len(first.movements) == 2 and len(first.allocations) == 2
    assert all(r.status == "consumed" and r.closed_at == NOW for r in first.reservations)
    assert [
        (m.batch_id, m.quantity_delta, m.quantity_after, m.order_id, m.order_item_id)
        for m in first.movements
    ] == [(70, Decimal(-8), Decimal(0), 31, 51), (71, Decimal(-4), Decimal(4), 31, 51)]
    assert sum((a.allocated_quantity for a in first.allocations), Decimal(0)) == 12
    assert all(m.movement_type == "sale" for m in first.movements)
    again = InventoryReservationService(u).consume_order_item(51)
    assert not again.changed and not again.movements
    assert len(u.inventory_allocations.allocations) == 2
    assert len(u.inventory_allocations.movements) == 2
    assert u.commits == 0
    assert len(u.audits) == 2


def test_consumption_checks_all_batches_before_deducting_any():
    u = FakeUOW()
    reserve(u)
    u.order.status = "confirmed"
    u.batches[71].status = "quarantined"
    conflict(lambda: InventoryReservationService(u).consume_order_item(51))
    assert u.batches[70].remaining_quantity == 8
    assert all(r.status == "reserved" for r in u.inventory_allocations.rows)
    assert not u.inventory_allocations.movements


def test_consumption_rejects_expired_hold():
    u = FakeUOW()
    reserve(u)
    u.order.status = "confirmed"
    u.now = EXPIRY
    conflict(lambda: InventoryReservationService(u).consume_order_item(51))


def test_consumption_rejects_prior_allocation():
    u = FakeUOW()
    reserve(u)
    u.order.status = "confirmed"
    u.inventory_allocations.add(
        OrderItemBatch(order_item_id=51, variant_id=8, batch_id=70, allocated_quantity=Decimal(1))
    )
    conflict(lambda: InventoryReservationService(u).consume_order_item(51))


def test_release_is_idempotent_does_not_deduct_or_add_sale():
    u = FakeUOW()
    reserve(u)
    svc = InventoryReservationService(u)
    first = svc.release_order_item(51)
    again = svc.release_order_item(51)
    assert first.changed and not again.changed
    assert all(r.status == "released" for r in first.reservations)
    assert all(b.remaining_quantity == 8 for b in u.batches.values())
    assert not u.inventory_allocations.movements
    assert len(u.audits) == 2
    conflict(lambda: reserve(u))


def test_reject_release_after_consumption():
    u = FakeUOW()
    reserve(u)
    u.order.status = "confirmed"
    InventoryReservationService(u).consume_order_item(51)
    conflict(lambda: InventoryReservationService(u).release_order_item(51))


def test_expire_command_requires_all_holds_due():
    u = FakeUOW()
    reserve(u)
    svc = InventoryReservationService(u)
    conflict(lambda: svc.close(ReservationCloseCommand(reservation_id=1, action="expired")))
    u.now = EXPIRY
    result = svc.close(ReservationCloseCommand(reservation_id=1, action="expired"))
    assert result.changed
    assert all(r.status == "expired" for r in result.reservations)
    assert not svc.close(ReservationCloseCommand(reservation_id=1, action="expired")).changed
    assert not u.inventory_allocations.movements


def test_close_command_dispatches_whole_item():
    u = FakeUOW()
    reserve(u)
    out = InventoryReservationService(u).close(
        ReservationCloseCommand(reservation_id=1, action="released")
    )
    assert len(out.reservations) == 2
    assert all(r.status == "released" for r in out.reservations)


def test_expiry_sweep_no_movement_and_bounded_and_idempotent():
    u = FakeUOW()
    reserve(u)
    u.now = EXPIRY
    svc = InventoryReservationService(u)
    assert svc.expire_due(limit=1) == 2  # one item, two FEFO batch holds
    assert len([r for r in u.inventory_allocations.rows if r.status == "expired"]) == 2
    assert svc.expire_due(limit=10) == 0
    assert all(r.status == "expired" for r in u.inventory_allocations.rows)
    assert u.batches[70].remaining_quantity == 8
    assert not u.inventory_allocations.movements


@pytest.mark.parametrize("limit", [0, -1, 1001])
def test_expiry_batch_limit_enforced(limit):
    with pytest.raises(ValueError):
        InventoryReservationService(FakeUOW()).expire_due(limit=limit)


def test_reservation_commands_reject_float_unaware_time_negative_or_extra_fields():
    for kwargs in (
        {"quantity": 1.5},
        {"quantity": -2},
        {"expires_at": datetime(2026, 12, 1)},
        {"unexpected": 1},
    ):
        args = {"order_item_id": 51, "quantity": "2", "expires_at": EXPIRY, **kwargs}
        with pytest.raises(ValidationError):
            StockReservationCommand(**args)


def test_no_public_reservation_endpoint_registered():
    from app.main import create_app

    assert all("reservation" not in path for path in create_app().openapi()["paths"])
