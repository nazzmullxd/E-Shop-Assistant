"""Phase 9.3 offline service contract, permissions, invariants and retries."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import IntegrityError

from app.errors import AppError
from app.schemas.inventory_contracts import BatchStatusChangeRequest, StockAdjustmentRequest
from app.services.inventory_writes import InventoryWriteService, adjustment_digest

NOW = datetime(2026, 11, 19, tzinfo=UTC)


class Writer:
    def __init__(self):
        self.variant = SimpleNamespace(
            id=8,
            is_active=True,
            allow_fractional_quantity=False,
            product=SimpleNamespace(requires_expiry_tracking=False),
        )
        self.batch = SimpleNamespace(
            id=70,
            variant_id=8,
            batch_code="LOT-A",
            received_quantity=Decimal("10"),
            remaining_quantity=Decimal("10"),
            received_at=NOW,
            created_at=NOW,
            expiry_date=date(2026, 12, 1),
            status="available",
            supplier_reference=None,
        )
        self.reserved = Decimal("0")
        self.operations = {}
        self.created_operations = []
        self.movements = []
        self.actions = []
        self.today = date(2026, 11, 19)

    def get_operation(self, actor, operation, key):
        self.actions.append("operation_lookup")
        return self.operations.get((actor, operation, key))

    def find_batch_variant_id(self, batch):
        self.actions.append("batch_lookup")
        return self.batch.variant_id if batch == self.batch.id else None

    def lock_variant(self, variant):
        self.actions.append("variant_lock")
        return self.variant if variant == self.variant.id else None

    def lock_batch(self, batch):
        self.actions.append("batch_lock")
        return self.batch if batch == self.batch.id else None

    def active_reserved_quantity(self, batch):
        self.actions.append("reserve_sum")
        return self.reserved

    def db_today(self):
        self.actions.append("db_clock")
        return self.today

    def add_movement(self, movement):
        self.actions.append("movement")
        self.movements.append(movement)

    def add_operation(self, operation):
        self.actions.append("operation")
        self.created_operations.append(operation)


class UOW:
    def __init__(self, role="inventory"):
        self.users = SimpleNamespace(get_by_id_for_update=self.get_actor)
        self.role = role
        self.actor_active = True
        self.inventory_writes = Writer()
        self.audit_logs = SimpleNamespace(add=self.audits_append)
        self.audits = []
        self.commits = self.rollbacks = self.flushes = 0
        self.fail = None
        self.lock_actor_called = False

    def get_actor(self, user_id):
        self.lock_actor_called = True
        return SimpleNamespace(id=user_id, role=self.role, is_active=self.actor_active)

    def audits_append(self, row):
        self.audits.append(row)

    def flush(self):
        self.flushes += 1
        if self.fail == "flush":
            raise RuntimeError("simulated ledger flush error")
        for row in self.inventory_writes.movements:
            row.id = getattr(row, "id", None) or 95
            row.created_at = getattr(row, "created_at", None) or NOW

    def commit(self):
        if self.fail == "commit":
            raise IntegrityError("INSERT", {}, Exception("simulated constraint"))
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def who(actor=31):
    return SimpleNamespace(user=SimpleNamespace(id=actor))


def change(uow, status, reason="Quality assessment"):
    return InventoryWriteService(uow).change_status(
        principal=who(), batch_id=70, payload=BatchStatusChangeRequest(status=status, reason=reason)
    )


def adjust(
    uow, kind="adjustment_out", qty="2", key="adjust-key-0001", reason="Count correction", batch=70
):
    return InventoryWriteService(uow).adjust(
        principal=who(),
        batch_id=batch,
        payload=StockAdjustmentRequest(movement_type=kind, quantity=qty, reason=reason),
        idempotency_key=key,
    )


def conflict(fn, code=409):
    with pytest.raises(AppError) as e:
        fn()
    assert e.value.status_code == code


def test_outbound_correction_has_negative_ledger_audit_idempotency_and_single_commit():
    uow = UOW()
    res = adjust(uow)
    assert res.batch.remaining_quantity == Decimal("8")
    assert res.batch.received_quantity == Decimal("10")
    assert res.movement.quantity_delta == Decimal("-2")
    assert res.movement.quantity_after == Decimal("8")
    assert res.movement.reason == "Count correction"
    assert res.movement.order_id is None
    assert res.movement.order_item_id is None
    assert uow.commits == 1 and len(uow.audits) == 1
    assert len(uow.inventory_writes.created_operations) == 1
    assert uow.inventory_writes.created_operations[0].operation_type == "stock_adjustment"
    assert uow.audits[0].after_data["movement_type"] == "adjustment_out"
    assert "reason" not in uow.audits[0].after_data
    actions = uow.inventory_writes.actions
    assert (
        actions.index("variant_lock") < actions.index("batch_lock") < actions.index("reserve_sum")
    )


def test_positive_correction_increases_book_capacity_and_balance():
    uow = UOW()
    result = adjust(uow, "adjustment_in", "3")
    assert result.batch.received_quantity == Decimal("13")
    assert result.batch.remaining_quantity == Decimal("13")
    assert result.movement.quantity_delta == Decimal("3")
    assert result.movement.quantity_after == Decimal("13")


@pytest.mark.parametrize(
    "kind,delta", [("damage", Decimal("-2")), ("adjustment_out", Decimal("-2"))]
)
def test_negative_correction_kinds(kind, delta):
    uow = UOW()
    assert adjust(uow, kind).movement.quantity_delta == delta


def test_no_stock_deduction_below_reserved_held_quantity():
    uow = UOW()
    uow.inventory_writes.reserved = Decimal("9")
    conflict(lambda: adjust(uow, qty="2"))
    assert uow.commits == 0 and not uow.inventory_writes.movements
    assert not uow.audits
    assert uow.rollbacks == 1
    assert adjust(uow, qty="1").batch.remaining_quantity == Decimal("9")


def test_reject_preexisting_over_reserved_state():
    uow = UOW()
    uow.inventory_writes.reserved = Decimal("11")
    conflict(lambda: adjust(uow, "adjustment_in", "1"))


@pytest.mark.parametrize("role", ["customer", "support", "bogus"])
def test_unprivileged_roles_cannot_adjust_or_set_status(role):
    uow = UOW(role)
    conflict(lambda: adjust(uow), 403)
    conflict(lambda: change(uow, "quarantined"), 403)
    assert not uow.inventory_writes.movements and not uow.audits


@pytest.mark.parametrize("role", ["inventory", "manager", "super_admin"])
def test_permitted_roles(role):
    assert adjust(UOW(role)).movement.id == 95
    assert change(UOW(role), "quarantined").changed is True


def test_disabled_staff_does_not_mutate_stock():
    uow = UOW()
    uow.actor_active = False
    conflict(lambda: adjust(uow), 403)
    conflict(lambda: change(uow, "quarantined"), 403)


def test_absent_batch_or_variant_is_404():
    uow = UOW()
    conflict(lambda: adjust(uow, batch=99), 404)
    uow.inventory_writes.variant.id = 9
    conflict(lambda: adjust(uow), 404)


def test_inactive_variant_does_not_accept_corrections_or_status_changes():
    uow = UOW()
    uow.inventory_writes.variant.is_active = False
    conflict(lambda: adjust(uow))
    conflict(lambda: change(uow, "quarantined"))


@pytest.mark.parametrize("kind", ["adjustment_out", "adjustment_in", "damage", "expiry_writeoff"])
def test_closed_batch_rejects_stock_mutations(kind):
    uow = UOW()
    uow.inventory_writes.batch.status = "closed"
    conflict(lambda: adjust(uow, kind))


def test_cannot_add_to_quarantined_or_expired_lot():
    for status in ("quarantined", "expired"):
        uow = UOW()
        uow.inventory_writes.batch.status = status
        conflict(lambda uow=uow: adjust(uow, "adjustment_in"))


def test_expired_lot_rejects_positive_stock_correction():
    uow = UOW()
    uow.inventory_writes.batch.expiry_date = date(2020, 1, 1)
    conflict(lambda: adjust(uow, "adjustment_in"))


def test_expiry_tracking_rejects_no_expiry_on_positive_correction():
    uow = UOW()
    uow.inventory_writes.variant.product.requires_expiry_tracking = True
    uow.inventory_writes.batch.expiry_date = None
    conflict(lambda: adjust(uow, "adjustment_in"))


def test_expiry_writeoff_only_for_expired_lot():
    uow = UOW()
    conflict(lambda: adjust(uow, "expiry_writeoff"))
    uow.inventory_writes.batch.expiry_date = date(2026, 11, 18)
    assert adjust(uow, "expiry_writeoff").movement.movement_type == "expiry_writeoff"


def test_expiry_writeoff_also_allowed_for_expired_status():
    uow = UOW()
    uow.inventory_writes.batch.expiry_date = None
    uow.inventory_writes.batch.status = "expired"
    assert adjust(uow, "expiry_writeoff").batch.remaining_quantity == Decimal("8")


def test_whole_units_for_whole_unit_variants_and_fractional_allowed_when_configured():
    uow = UOW()
    conflict(lambda: adjust(uow, qty="1.125"), 422)
    uow.inventory_writes.variant.allow_fractional_quantity = True
    assert adjust(uow, qty="1.125").movement.quantity_delta == Decimal("-1.125")


def test_adjustment_cap_enforced():
    uow = UOW()
    uow.inventory_writes.batch.received_quantity = Decimal("999999999.999")
    conflict(lambda: adjust(uow, "adjustment_in", "1"))
    uow.inventory_writes.batch.received_quantity = Decimal("10")
    conflict(lambda: adjust(uow, "adjustment_out", "11"))


def test_invalid_idempotency_key_before_db_or_stock_lock():
    uow = UOW()
    conflict(lambda: adjust(uow, key="bad"), 422)
    assert not uow.lock_actor_called


def test_replay_returns_original_persisted_snapshot_without_mutation():
    uow = UOW()
    original = adjust(uow)
    op = uow.inventory_writes.created_operations[0]
    uow.inventory_writes.operations[(31, "stock_adjustment", "adjust-key-0001")] = op
    uow.inventory_writes.batch.remaining_quantity = Decimal("1")
    replay = adjust(uow)
    assert replay.replayed is True
    assert replay.batch.remaining_quantity == original.batch.remaining_quantity
    assert len(uow.inventory_writes.movements) == 1 and len(uow.audits) == 1
    assert uow.commits == 1 and uow.rollbacks == 1
    assert uow.inventory_writes.actions.count("variant_lock") == 1


def test_reused_key_for_changed_adjustment_is_conflict():
    uow = UOW()
    adjust(uow)
    op = uow.inventory_writes.created_operations[0]
    uow.inventory_writes.operations[(31, "stock_adjustment", "adjust-key-0001")] = op
    conflict(lambda: adjust(uow, "damage"))
    assert len(uow.inventory_writes.movements) == 1


def test_hash_is_stable_for_whitespace_normalization_and_sensitive_to_batch():
    a = StockAdjustmentRequest(movement_type="damage", quantity="2", reason="  damaged    bottles ")
    b = StockAdjustmentRequest(movement_type="damage", quantity="2.000", reason="damaged bottles")
    assert adjustment_digest(70, a) == adjustment_digest(70, b)
    assert adjustment_digest(70, a) != adjustment_digest(71, b)


def test_ledger_flush_failure_triggers_rollback_without_committing():
    uow = UOW()
    uow.fail = "flush"
    with pytest.raises(RuntimeError):
        adjust(uow)
    assert uow.commits == 0 and uow.rollbacks == 1
    assert not uow.inventory_writes.created_operations


def test_commit_integrity_conflict_sanitized():
    uow = UOW()
    uow.fail = "commit"
    conflict(lambda: adjust(uow))
    assert uow.rollbacks == 1


def test_status_quarantine_and_release_preserve_quantity_and_emit_audit():
    uow = UOW()
    old = uow.inventory_writes.batch.remaining_quantity
    result = change(uow, "quarantined")
    assert result.changed and result.batch.status == "quarantined"
    assert uow.commits == 1 and len(uow.audits) == 1
    assert not uow.inventory_writes.movements
    assert uow.audits[0].before_data == {"status": "available"}
    assert uow.audits[0].after_data == {"status": "quarantined", "reason": "Quality assessment"}
    result = change(uow, "available")
    assert result.changed and result.batch.status == "available"
    assert uow.inventory_writes.batch.remaining_quantity == old
    assert len(uow.audits) == 2


@pytest.mark.parametrize("status", ["quarantined", "expired", "closed"])
def test_status_rejects_active_reservations(status):
    uow = UOW()
    uow.inventory_writes.reserved = Decimal("1")
    if status == "closed":
        uow.inventory_writes.batch.remaining_quantity = Decimal("0")
    if status == "expired":
        uow.inventory_writes.batch.expiry_date = date(2020, 1, 1)
    conflict(lambda: change(uow, status))
    assert not uow.audits


def test_expiration_transition_requires_elapsed_expiry_date():
    uow = UOW()
    conflict(lambda: change(uow, "expired"))
    uow.inventory_writes.batch.expiry_date = date(2026, 11, 18)
    assert change(uow, "expired").changed


def test_close_requires_empty_remaining_stock():
    uow = UOW()
    conflict(lambda: change(uow, "closed"))
    uow.inventory_writes.batch.remaining_quantity = Decimal("0")
    assert change(uow, "closed").changed


def test_closed_status_is_terminal():
    uow = UOW()
    uow.inventory_writes.batch.status = "closed"
    conflict(lambda: change(uow, "available"))
    conflict(lambda: change(uow, "quarantined"))


def test_expired_status_cannot_be_released_directly():
    uow = UOW()
    uow.inventory_writes.batch.status = "expired"
    conflict(lambda: change(uow, "available"))


def test_release_from_quarantine_refuses_expired_or_undated_tracked_lot():
    uow = UOW()
    uow.inventory_writes.batch.status = "quarantined"
    uow.inventory_writes.batch.expiry_date = date(2020, 1, 1)
    conflict(lambda: change(uow, "available"))
    uow.inventory_writes.batch.expiry_date = None
    uow.inventory_writes.variant.product.requires_expiry_tracking = True
    conflict(lambda: change(uow, "available"))


def test_identical_status_is_noop_with_no_audit_or_commit():
    uow = UOW()
    result = change(uow, "available")
    assert not result.changed
    assert uow.commits == 0 and uow.rollbacks == 1 and not uow.audits


def test_status_commit_integrity_conflict_rolls_back():
    uow = UOW()
    uow.fail = "commit"
    conflict(lambda: change(uow, "quarantined"))
    assert uow.rollbacks == 1


@pytest.mark.parametrize(
    "body",
    [
        {"movement_type": "sale", "quantity": "1", "reason": "a valid reason"},
        {"movement_type": "adjustment_in", "quantity": "0", "reason": "valid reason"},
        {"movement_type": "adjustment_out", "quantity": 1.125, "reason": "valid reason"},
        {"movement_type": "damage", "quantity": "1.0001", "reason": "valid reason"},
        {"movement_type": "damage", "quantity": "1", "reason": " x "},
        {
            "movement_type": "damage",
            "quantity": "1",
            "reason": "valid reason",
            "quantity_after": "100",
        },
    ],
)
def test_invalid_adjustment_contracts_fail(body):
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        StockAdjustmentRequest.model_validate(body)
