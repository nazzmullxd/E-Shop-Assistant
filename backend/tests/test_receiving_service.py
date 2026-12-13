"""Offline receipt service checks; isolated fake UoW makes side effects observable."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import IntegrityError

from app.errors import AppError
from app.schemas.inventory_contracts import StockReceiptRequest
from app.services.inventory_writes import (
    InventoryWriteService,
    check_quantity_unit,
    request_digest,
)

NOW = datetime(2026, 11, 19, 1, tzinfo=UTC)


class Writer:
    def __init__(self):
        self.variant = SimpleNamespace(
            id=8,
            is_active=True,
            allow_fractional_quantity=False,
            product=SimpleNamespace(requires_expiry_tracking=False),
        )
        self.operations = {}
        self.codes = set()
        self.batches = []
        self.movements = []
        self.created_operations = []
        self.fail_stage = None
        self.actions = []

    def get_operation(self, actor_id, operation, key):
        self.actions.append("lookup")
        return self.operations.get((actor_id, operation, key))

    def lock_variant(self, variant_id):
        self.actions.append("variant_lock")
        return self.variant if variant_id == self.variant.id else None

    def db_today(self):
        self.actions.append("db_clock")
        return date(2026, 11, 19)

    def get_conflicting_batch_code(self, variant_id, code):
        self.actions.append("check_code")
        return SimpleNamespace(id=90) if (variant_id, code) in self.codes else None

    def add_batch(self, batch):
        self.actions.append("batch")
        self.batches.append(batch)

    def add_movement(self, movement):
        self.actions.append("movement")
        self.movements.append(movement)

    def add_operation(self, operation):
        self.actions.append("idempotency")
        self.created_operations.append(operation)


class Users:
    def __init__(self, role="inventory", active=True):
        self.role, self.active = role, active
        self.calls = []

    def get_by_id_for_update(self, actor_id):
        self.calls.append(actor_id)
        return SimpleNamespace(id=actor_id, role=self.role, is_active=self.active)


class UOW:
    def __init__(self, role="inventory"):
        self.users = Users(role)
        self.inventory_writes = Writer()
        self.audit_logs = SimpleNamespace(add=self.add_audit)
        self.audits = []
        self.commits = 0
        self.rollbacks = 0
        self.flushes = 0
        self.fail_stage = None

    def add_audit(self, row):
        self.audits.append(row)

    def flush(self):
        self.flushes += 1
        if self.fail_stage == "flush" and self.flushes == 2:
            raise RuntimeError("simulated movement failure")
        for row in self.inventory_writes.batches:
            row.id = getattr(row, "id", None) or 70
            row.received_at = getattr(row, "received_at", None) or NOW
            row.created_at = getattr(row, "created_at", None) or NOW
        for row in self.inventory_writes.movements:
            row.id = getattr(row, "id", None) or 95
            row.created_at = getattr(row, "created_at", None) or NOW

    def commit(self):
        if self.fail_stage == "commit_integrity":
            raise IntegrityError("INSERT", {}, Exception("unique key"))
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def principal(actor_id=31):
    return SimpleNamespace(user=SimpleNamespace(id=actor_id))


def receipt(uow, *, payload=None, key="receipt-0001", variant_id=8, actor=31):
    return InventoryWriteService(uow).receive(
        principal=principal(actor),
        variant_id=variant_id,
        payload=payload or StockReceiptRequest(quantity="10", batch_code="LOT-01"),
        idempotency_key=key,
    )


def test_receipt_writes_matching_batch_movement_audit_and_token_in_one_commit():
    uow = UOW()
    result = receipt(uow)
    assert result.replayed is False
    assert result.batch.id == 70 and result.movement.batch_id == 70
    assert result.batch.received_quantity == result.batch.remaining_quantity == Decimal("10")
    assert result.movement.quantity_delta == result.movement.quantity_after == Decimal("10")
    assert result.movement.movement_type == "receipt"
    assert len(uow.audits) == len(uow.inventory_writes.created_operations) == 1
    assert uow.commits == 1 and uow.rollbacks == 0
    audit = uow.audits[0]
    assert audit.after_data == {
        "variant_id": 8,
        "batch_id": 70,
        "movement_id": 95,
        "status": "available",
    }
    op = uow.inventory_writes.created_operations[0]
    assert op.idempotency_key == "receipt-0001"
    assert op.request_hash == request_digest(
        8, StockReceiptRequest(quantity="10", batch_code="lot-01")
    )
    assert op.response_data["batch"]["id"] == 70
    assert uow.inventory_writes.actions.index("variant_lock") < uow.inventory_writes.actions.index(
        "batch"
    )
    assert uow.inventory_writes.actions.index("batch") < uow.inventory_writes.actions.index(
        "movement"
    )
    assert uow.inventory_writes.actions.index("movement") < uow.inventory_writes.actions.index(
        "idempotency"
    )


def test_identical_replay_returns_original_snapshot_without_creating_stock():
    uow = UOW()
    original = receipt(uow)
    op = uow.inventory_writes.created_operations[0]
    uow.inventory_writes.operations[(31, "stock_receipt", "receipt-0001")] = op
    again = receipt(uow)
    assert again.replayed is True and again.batch == original.batch
    assert again.movement == original.movement
    assert uow.commits == 1 and uow.rollbacks == 1
    assert (
        len(uow.inventory_writes.batches)
        == len(uow.inventory_writes.movements)
        == len(uow.audits)
        == 1
    )
    assert uow.inventory_writes.actions.count("variant_lock") == 1


def test_same_key_different_payload_is_conflict_without_stock_change():
    uow = UOW()
    receipt(uow)
    op = uow.inventory_writes.created_operations[0]
    uow.inventory_writes.operations[(31, "stock_receipt", "receipt-0001")] = op
    with pytest.raises(AppError) as e:
        receipt(uow, payload=StockReceiptRequest(quantity="11", batch_code="LOT-01"))
    assert e.value.status_code == 409
    assert uow.commits == 1 and len(uow.inventory_writes.batches) == 1


@pytest.mark.parametrize(
    "key", [None, "", "key", "spaces key", "\ninvalid-key", "key/invalid", "é" * 9, "a" * 129]
)
def test_idempotency_key_is_required_and_strict(key):
    uow = UOW()
    with pytest.raises(AppError) as e:
        receipt(uow, key=key)
    assert e.value.status_code == 422 and not uow.users.calls


@pytest.mark.parametrize("role", ["customer", "support", "unknown"])
def test_unprivileged_roles_cannot_receive(role):
    uow = UOW(role)
    with pytest.raises(AppError) as e:
        receipt(uow)
    assert e.value.status_code == 403
    assert not uow.inventory_writes.batches


@pytest.mark.parametrize("role", ["inventory", "manager", "super_admin"])
def test_authorized_staff_can_receive(role):
    uow = UOW(role)
    assert receipt(uow).batch.id == 70


def test_inactive_staff_is_denied():
    uow = UOW()
    uow.users.active = False
    with pytest.raises(AppError) as e:
        receipt(uow)
    assert e.value.status_code == 403


def test_inactive_or_unknown_variant_does_not_create_stock():
    uow = UOW()
    uow.inventory_writes.variant.is_active = False
    with pytest.raises(AppError) as e:
        receipt(uow)
    assert e.value.status_code == 409
    uow.inventory_writes.variant.is_active = True
    with pytest.raises(AppError) as e:
        receipt(uow, variant_id=999)
    assert e.value.status_code == 404
    assert not uow.inventory_writes.batches


def test_fractional_receipts_only_for_fractional_variants():
    uow = UOW()
    payload = StockReceiptRequest(quantity="1.250")
    with pytest.raises(AppError) as e:
        receipt(uow, payload=payload)
    assert e.value.status_code == 422
    uow.inventory_writes.variant.allow_fractional_quantity = True
    result = receipt(uow, payload=payload)
    assert result.batch.received_quantity == Decimal("1.250")


def test_expiry_tracking_requires_date_for_sellable_receipt():
    uow = UOW()
    uow.inventory_writes.variant.product.requires_expiry_tracking = True
    with pytest.raises(AppError) as e:
        receipt(uow)
    assert e.value.status_code == 422
    result = receipt(uow, payload=StockReceiptRequest(quantity="1", expiry_date=date(2026, 11, 19)))
    assert result.batch.expiry_date == date(2026, 11, 19)


def test_expired_batches_must_be_quarantined():
    uow = UOW()
    old = date(2020, 1, 1)
    with pytest.raises(AppError) as e:
        receipt(uow, payload=StockReceiptRequest(quantity="1", expiry_date=old))
    assert e.value.status_code == 409
    result = receipt(
        uow, payload=StockReceiptRequest(quantity="1", expiry_date=old, status="quarantined")
    )
    assert result.batch.status == "quarantined"


def test_duplicate_code_blocked_before_persistence():
    uow = UOW()
    uow.inventory_writes.codes.add((8, "LOT-01"))
    with pytest.raises(AppError) as e:
        receipt(uow)
    assert e.value.status_code == 409
    assert not uow.inventory_writes.batches


def test_flush_failure_rolls_back_before_token_and_audit_commit():
    uow = UOW()
    uow.fail_stage = "flush"
    with pytest.raises(RuntimeError):
        receipt(uow)
    assert uow.rollbacks == 1 and uow.commits == 0
    assert not uow.inventory_writes.created_operations and not uow.audits


def test_integrity_conflict_does_not_commit_and_has_sanitized_response():
    uow = UOW()
    uow.fail_stage = "commit_integrity"
    with pytest.raises(AppError) as e:
        receipt(uow)
    assert e.value.status_code == 409
    assert "unique key" not in str(e.value)
    assert uow.rollbacks == 1 and uow.commits == 0


def test_digest_includes_variant_and_canonical_batch_identifier():
    a = StockReceiptRequest(quantity="3", batch_code=" lot-a ")
    b = StockReceiptRequest(quantity="3", batch_code="LOT-A")
    assert request_digest(1, a) == request_digest(1, b)
    assert request_digest(1, a) != request_digest(2, a)


def test_stock_quantity_helpers_reject_fraction_when_disallowed():
    check_quantity_unit(Decimal("2.000"), False)
    with pytest.raises(AppError):
        check_quantity_unit(Decimal("2.001"), False)
    check_quantity_unit(Decimal("2.001"), True)
