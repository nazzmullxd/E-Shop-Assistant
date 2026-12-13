"""Phase 9.6 cross-operation acceptance: whole-item invariants and replay safety.

These tests are intentionally offline. They do not prove PostgreSQL locking or
commit durability; the opt-in physical database gate is separate.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest
from test_inventory_reservations import (
    EXPIRY,
    NOW,
    FakeUOW,
    batch,
    conflict,
    reserve,
)

from app.models.inventory import InventoryReservation
from app.services.inventory_reservations import InventoryReservationService


def _assert_held_not_above_physical(u):
    for b in u.batches.values():
        held = sum(
            (
                Decimal(r.reserved_quantity)
                for r in u.inventory_allocations.rows
                if r.batch_id == b.id and r.status == "reserved"
            ),
            Decimal(0),
        )
        assert Decimal(0) <= held <= Decimal(b.remaining_quantity)


def test_fefo_reserve_then_consume_is_ledger_and_allocation_consistent():
    u = FakeUOW("12")
    svc = InventoryReservationService(u)
    created = reserve(u)
    assert created.changed
    assert [r.batch_id for r in created.reservations] == [70, 71]
    assert [(b.id, b.remaining_quantity) for b in u.batches.values()] == [(70, 8), (71, 8)]
    assert not u.inventory_allocations.movements
    assert not u.inventory_allocations.allocations
    _assert_held_not_above_physical(u)
    assert not reserve(u).changed  # replay: no additional holds/audit
    u.order.status = "confirmed"
    consumed = svc.consume_order_item(51)
    assert consumed.changed
    assert not svc.consume_order_item(51).changed  # no second sale
    assert len(u.inventory_allocations.movements) == 2
    assert len(u.inventory_allocations.allocations) == 2
    assert (
        sum((Decimal(a.allocated_quantity) for a in consumed.allocations), Decimal(0))
        == u.item.quantity
    )
    assert all(
        m.order_id == u.order.id and m.order_item_id == u.item.id for m in consumed.movements
    )
    for lot in u.batches.values():
        sales = [m for m in consumed.movements if m.batch_id == lot.id]
        assert len(sales) == 1
        assert sales[0].quantity_after == lot.remaining_quantity
        assert sales[0].quantity_delta == -next(
            a.allocated_quantity for a in consumed.allocations if a.batch_id == lot.id
        )
    _assert_held_not_above_physical(u)
    assert len(u.audits) == 2
    assert u.commits == 0  # order-level caller must own transaction


def test_reservation_release_frees_hold_without_stock_movement():
    u = FakeUOW("10")
    reserve(u, "10")
    svc = InventoryReservationService(u)
    result = svc.release_order_item(51)
    assert result.changed and len(result.reservations) == 2
    assert not svc.release_order_item(51).changed
    assert all(r.status == "released" for r in u.inventory_allocations.rows)
    assert all(b.remaining_quantity == 8 for b in u.batches.values())
    assert not u.inventory_allocations.movements
    assert not u.inventory_allocations.allocations
    _assert_held_not_above_physical(u)
    conflict(lambda: reserve(u, "10"))  # terminal lifecycle not reusable


def test_due_worker_expires_both_fefo_holds_in_one_item_even_limit_one():
    u = FakeUOW("12")
    reserve(u)
    u.now = EXPIRY
    u.actions.clear()
    svc = InventoryReservationService(u)
    assert svc.expire_due(limit=1) == 2  # bounded by items, not batch holds
    assert all(
        r.status == "expired" and r.closed_at == EXPIRY for r in u.inventory_allocations.rows
    )
    assert svc.expire_due(limit=1) == 0
    assert u.actions.index("order_lock") < u.actions.index("variant_lock")
    assert u.actions.index("variant_lock") < u.actions.index("batch_lock:70")
    assert not u.inventory_allocations.movements
    assert not u.inventory_allocations.allocations
    assert len(u.audits) == 2  # reserve + single sweep


def test_due_worker_never_partially_expires_split_item_with_mixed_deadlines():
    u = FakeUOW("12")
    reserve(u)
    u.inventory_allocations.rows[1].expires_at = EXPIRY + timedelta(minutes=20)
    u.now = EXPIRY
    svc = InventoryReservationService(u)
    assert svc.expire_due(limit=1) == 0
    assert all(r.status == "reserved" for r in u.inventory_allocations.rows)
    assert not u.inventory_allocations.movements
    u.now = EXPIRY + timedelta(minutes=20)
    assert svc.expire_due(limit=1) == 2
    assert all(r.status == "expired" for r in u.inventory_allocations.rows)


def test_partial_deadline_group_does_not_starve_other_due_order_items():
    u = FakeUOW("12")
    reserve(u)
    u.inventory_allocations.rows[1].expires_at = EXPIRY + timedelta(minutes=20)
    u.batches[72] = batch(72, "2")
    other = InventoryReservation(
        order_item_id=101,
        variant_id=8,
        batch_id=72,
        reserved_quantity=Decimal("1"),
        status="reserved",
        expires_at=EXPIRY,
    )
    u.extra_items[101] = type(u.item)(id=101, order_id=31, variant_id=8, quantity=Decimal("1"))
    u.inventory_allocations.add(other)
    u.now = EXPIRY
    assert InventoryReservationService(u).expire_due(limit=1) == 1
    assert other.status == "expired"
    assert [r.status for r in u.inventory_allocations.rows[:2]] == ["reserved", "reserved"]


def test_due_worker_does_not_touch_newly_consumed_or_released_holds():
    u = FakeUOW("12")
    reserve(u)
    u.now = EXPIRY
    original = u.inventory_allocations.due_reservation_candidates

    def raced_candidates(now, limit):
        selected = original(now, limit)
        # Simulate a successful competing order transition between the unlocked
        # candidate query and the order row lock.
        for r in u.inventory_allocations.rows:
            r.status = "released"
            r.closed_at = now
        return selected

    u.inventory_allocations.due_reservation_candidates = raced_candidates
    assert InventoryReservationService(u).expire_due(limit=1) == 0
    assert all(r.status == "released" for r in u.inventory_allocations.rows)
    assert not u.inventory_allocations.movements


def test_due_worker_mixed_terminal_and_active_hold_is_conflict_not_partial_repair():
    u = FakeUOW("12")
    reserve(u)
    u.now = EXPIRY
    u.inventory_allocations.rows[0].status = "released"
    u.inventory_allocations.rows[0].closed_at = NOW
    conflict(lambda: InventoryReservationService(u).expire_due(limit=1))
    assert [r.status for r in u.inventory_allocations.rows] == ["released", "reserved"]
    assert not u.inventory_allocations.movements


def test_due_worker_rechecks_depleted_or_modified_hold_under_lock():
    u = FakeUOW("12")
    reserve(u)
    u.now = EXPIRY
    original = u.inventory_allocations.due_reservation_candidates

    def raced_candidates(now, limit):
        chosen = original(now, limit)
        u.inventory_allocations.rows[1].expires_at = EXPIRY + timedelta(minutes=1)
        return chosen

    u.inventory_allocations.due_reservation_candidates = raced_candidates
    assert InventoryReservationService(u).expire_due(limit=1) == 0
    assert [r.status for r in u.inventory_allocations.rows] == ["reserved", "reserved"]


def test_expiry_worker_requires_whole_item_and_does_not_create_a_public_endpoint():
    from app.main import create_app
    from app.repositories.inventory import InventoryAllocationRepository

    paths = set(create_app().openapi()["paths"])
    assert not any("/reservations" in path for path in paths)
    assert (
        "order_item_id" in InventoryAllocationRepository.due_reservation_candidates.__doc__
        or "order items" in InventoryAllocationRepository.due_reservation_candidates.__doc__
    )


@pytest.mark.parametrize("quantity", ["12", "17"])
def test_pending_reservations_never_allocate_more_than_available(quantity):
    u = FakeUOW(quantity)
    if quantity == "17":
        conflict(lambda: reserve(u, quantity))
        assert not u.inventory_allocations.rows
        assert not u.inventory_allocations.movements
    else:
        reserve(u, quantity)
        _assert_held_not_above_physical(u)


def test_stale_expired_reservations_prevent_double_allocation_until_closed():
    u = FakeUOW("8", [batch(70, "8")])
    other = InventoryReservation(
        order_item_id=101,
        variant_id=8,
        batch_id=70,
        reserved_quantity=Decimal("5"),
        status="reserved",
        expires_at=NOW - timedelta(minutes=1),
    )
    u.extra_items[101] = type(u.item)(id=101, order_id=31, variant_id=8, quantity=Decimal("5"))
    u.inventory_allocations.add(other)
    conflict(lambda: reserve(u, "8"))
    assert InventoryReservationService(u).expire_due(limit=1) == 1
    assert other.status == "expired"
    assert reserve(u, "8").changed
    _assert_held_not_above_physical(u)
