"""Phase 9 Part 1: offline contract, integrity and scope acceptance tests."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import CheckConstraint, Index, UniqueConstraint

from app.models.catalog import ProductVariant
from app.models.inventory import (
    InventoryBatch,
    InventoryMovement,
    InventoryReservation,
    OrderItemBatch,
)
from app.models.views import VariantInventoryAvailability
from app.schemas.inventory_contracts import (
    BatchStatusChangeRequest,
    InventoryAvailabilityRead,
    InventoryBatchRead,
    InventoryMovementListQuery,
    InventoryMovementRead,
    ReservationCloseCommand,
    StockAdjustmentRequest,
    StockReceiptRequest,
    StockReservationCommand,
)
from app.security.permissions import Permission, role_has_permission


@pytest.mark.parametrize(
    "model,data",
    [
        (
            StockReceiptRequest,
            {
                "quantity": "3.125",
                "batch_code": " lot-01 ",
                "supplier_reference": "  Supply   23  ",
            },
        ),
        (
            StockAdjustmentRequest,
            {"movement_type": "damage", "quantity": "1.100", "reason": " Damaged   stock "},
        ),
        (BatchStatusChangeRequest, {"status": "quarantined", "reason": " Vendor recall "}),
        (
            StockReservationCommand,
            {
                "order_item_id": 4,
                "quantity": "2",
                "expires_at": datetime.now(UTC) + timedelta(minutes=15),
            },
        ),
        (ReservationCloseCommand, {"reservation_id": 4, "action": "released"}),
        (InventoryMovementListQuery, {"variant_id": 4, "from_date": date(2026, 1, 1)}),
    ],
)
def test_contracts_accept_valid_inputs(model, data):
    assert model(**data)


def test_receipt_normalizes_identifiers_and_never_accepts_balance_override():
    request = StockReceiptRequest(
        quantity="10.125", batch_code="  lot-a1  ", supplier_reference="  From   X "
    )
    assert request.batch_code == "LOT-A1"
    assert request.supplier_reference == "From X"
    assert request.quantity == Decimal("10.125")
    assert request.status == "available"
    with pytest.raises(ValidationError):
        StockReceiptRequest(quantity="1", remaining_quantity="999")


@pytest.mark.parametrize(
    "quantity", ["0", "-1", "1.0001", "9999999999.000", "nan", "Infinity", 2.2, True]
)
def test_receipt_rejects_invalid_quantity(quantity):
    with pytest.raises(ValidationError):
        StockReceiptRequest(quantity=quantity)


@pytest.mark.parametrize(
    "extra",
    [
        {"batch_code": ""},
        {"batch_code": "a/b"},
        {"batch_code": "x" * 101},
        {"supplier_reference": " "},
        {"supplier_reference": "x" * 151},
        {"status": "expired"},
        {"status": "closed"},
    ],
)
def test_receipt_rejects_invalid_fields(extra):
    with pytest.raises(ValidationError):
        StockReceiptRequest(quantity="2", **extra)


@pytest.mark.parametrize(
    "movement_type,sign",
    [
        ("adjustment_in", 1),
        ("adjustment_out", -1),
        ("damage", -1),
        ("expiry_writeoff", -1),
    ],
)
def test_adjustments_have_server_determined_direction(movement_type, sign):
    request = StockAdjustmentRequest(
        movement_type=movement_type, quantity="0.125", reason="verified count"
    )
    assert request.signed_delta == Decimal(sign) * Decimal("0.125")
    with pytest.raises(ValidationError):
        StockAdjustmentRequest(
            movement_type=movement_type,
            quantity="0.125",
            reason="verified count",
            quantity_delta="999",
        )


@pytest.mark.parametrize(
    "bad",
    [
        {"movement_type": "sale", "quantity": "1", "reason": "counted"},
        {"movement_type": "receipt", "quantity": "1", "reason": "counted"},
        {"movement_type": "adjustment_out", "quantity": "0", "reason": "counted"},
        {"movement_type": "adjustment_out", "quantity": 0.25, "reason": "counted"},
        {"movement_type": "adjustment_out", "quantity": "1", "reason": " "},
    ],
)
def test_adjustment_request_rejects_unsafe_payloads(bad):
    with pytest.raises(ValidationError):
        StockAdjustmentRequest(**bad)


@pytest.mark.parametrize("status", ["available", "quarantined", "expired", "closed"])
def test_status_contract_accepts_valid_statuses(status):
    assert BatchStatusChangeRequest(status=status, reason="Stock verified").status == status


@pytest.mark.parametrize("status", ["deleted", "pending", "", "reserved"])
def test_status_contract_rejects_unrecognized_statuses(status):
    with pytest.raises(ValidationError):
        BatchStatusChangeRequest(status=status, reason="Stock verified")


def test_reservation_is_order_item_scoped_and_explicitly_timezone_aware():
    when = datetime(2026, 11, 20, 10, tzinfo=UTC)
    command = StockReservationCommand(order_item_id=3, quantity="0.500", expires_at=when)
    assert command.order_item_id == 3
    with pytest.raises(ValidationError):
        StockReservationCommand(order_item_id=3, quantity="1", expires_at=when.replace(tzinfo=None))
    with pytest.raises(ValidationError):
        StockReservationCommand(order_item_id=0, quantity="1", expires_at=when)
    with pytest.raises(ValidationError):
        StockReservationCommand(order_item_id=3, quantity="1", expires_at=when, customer_id=10)


@pytest.mark.parametrize("action", ["consumed", "released", "expired"])
def test_reservation_closure_allows_terminal_states_only(action):
    assert ReservationCloseCommand(reservation_id=1, action=action)
    with pytest.raises(ValidationError):
        ReservationCloseCommand(reservation_id=1, action="reserved")


def test_inventory_list_filters_are_bounded_and_date_ordered():
    assert InventoryMovementListQuery().page == 1
    with pytest.raises(ValidationError):
        InventoryMovementListQuery(per_page=101)
    with pytest.raises(ValidationError):
        InventoryMovementListQuery(from_date=date(2026, 12, 31), to_date=date(2026, 1, 1))


def test_availability_contract_matches_existing_view_projection():
    assert set(InventoryAvailabilityRead.model_fields) == {
        column.name for column in VariantInventoryAvailability.__table__.columns
    }
    read = InventoryAvailabilityRead(
        variant_id=1,
        available_quantity="0.000",
        quarantined_quantity="2.000",
        expired_unreconciled_quantity="3.000",
        next_expiry_date=None,
    )
    assert read.available_quantity == 0
    with pytest.raises(ValidationError):
        InventoryAvailabilityRead(
            variant_id=1,
            available_quantity="-1",
            quarantined_quantity="0",
            expired_unreconciled_quantity="0",
        )


def test_batch_read_reflects_existing_persisted_fields():
    fields = set(InventoryBatchRead.model_fields)
    assert fields <= {col.name for col in InventoryBatch.__table__.columns}
    assert "actor_user_id" not in fields


def test_ledger_read_does_not_accept_zero_delta():
    row = dict(
        id=1,
        variant_id=2,
        batch_id=3,
        movement_type="sale",
        quantity_delta="-1",
        quantity_after="4",
        reason=None,
        order_id=3,
        order_item_id=4,
        actor_user_id=5,
        created_at=datetime.now(UTC),
    )
    assert InventoryMovementRead(**row).quantity_delta == -1
    with pytest.raises(ValidationError):
        InventoryMovementRead(**(row | {"quantity_delta": "0"}))


def test_inventory_tables_already_enforce_balance_and_reference_constraints():
    batch_checks = {
        constraint.name
        for constraint in InventoryBatch.__table__.constraints
        if isinstance(constraint, CheckConstraint)
    }
    movement_checks = {
        constraint.name
        for constraint in InventoryMovement.__table__.constraints
        if isinstance(constraint, CheckConstraint)
    }
    reservation_checks = {
        constraint.name
        for constraint in InventoryReservation.__table__.constraints
        if isinstance(constraint, CheckConstraint)
    }
    assert {
        "ck_inventory_batches_" + name
        for name in (
            "received_quantity_positive",
            "remaining_quantity_nonnegative",
            "remaining_not_above_received",
            "status_allowed",
        )
    } <= batch_checks
    assert {
        "ck_inventory_movements_" + name
        for name in (
            "quantity_delta_nonzero",
            "quantity_after_nonnegative",
            "movement_direction_matches_type",
            "sale_and_return_require_order_item",
        )
    } <= movement_checks
    assert {
        "ck_inventory_reservations_" + name
        for name in (
            "reserved_quantity_positive",
            "closed_at_matches_status",
        )
    } <= reservation_checks
    assert any(isinstance(c, UniqueConstraint) for c in OrderItemBatch.__table__.constraints)
    assert any(
        isinstance(i, Index) and i.name == "uq_inventory_reservations_active_item_batch"
        for i in InventoryReservation.__table__.indexes
    )
    assert "reorder_level" in ProductVariant.__table__.columns


@pytest.mark.parametrize(
    "permission",
    [
        Permission.INVENTORY_READ,
        Permission.INVENTORY_ADJUST,
        Permission.INVENTORY_BATCHES_MANAGE,
        Permission.INVENTORY_LEDGER_READ,
    ],
)
def test_inventory_permissions_are_staff_scoped(permission):
    for role in ("inventory", "manager", "super_admin"):
        assert role_has_permission(role, permission)
    for role in ("customer", "support", "unknown"):
        assert not role_has_permission(role, permission)


def test_inventory_routes_only_expose_operations_through_part3(client: TestClient):
    paths = client.get("/openapi.json").json()["paths"]
    inventory_paths = {
        path: set(methods)
        for path, methods in paths.items()
        if path.startswith("/api/v1/admin/inventory")
    }
    baseline = {
        "/api/v1/admin/inventory/variants/{variant_id}/batches": {"post"},
        "/api/v1/admin/inventory/batches/{batch_id}/adjustments": {"post"},
        "/api/v1/admin/inventory/batches/{batch_id}/status": {"patch"},
    }
    for path, allowed in baseline.items():
        assert path in inventory_paths and allowed <= inventory_paths[path]
    assert inventory_paths["/api/v1/admin/inventory/variants/{variant_id}/batches"] >= {
        "post",
        "get",
    }
    assert not any(path.startswith("/api/v1/customers/me/inventory") for path in paths)
    assert {"get"} == set(paths["/api/v1/products"])
