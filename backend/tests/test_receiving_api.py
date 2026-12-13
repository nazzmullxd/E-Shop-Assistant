"""HTTP acceptance: permissions, cache headers, Idempotency-Key, and routing."""

from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.dependencies import get_current_principal, get_inventory_write_service, get_session_service
from app.schemas.inventory_contracts import (
    InventoryBatchRead,
    InventoryMovementRead,
    StockReceiptResult,
)

ROOT = "/api/v1/admin/inventory/variants/8/batches"
NOW = datetime(2026, 11, 19, tzinfo=UTC)


def example(replayed=False):
    return StockReceiptResult(
        batch=InventoryBatchRead(
            id=70,
            variant_id=8,
            batch_code="LOT-01",
            received_quantity="2",
            remaining_quantity="2",
            received_at=NOW,
            created_at=NOW,
            status="available",
            expiry_date=date(2026, 12, 1),
            supplier_reference="S-9",
        ),
        movement=InventoryMovementRead(
            id=95,
            variant_id=8,
            batch_id=70,
            movement_type="receipt",
            quantity_delta="2",
            quantity_after="2",
            reason=None,
            order_id=None,
            order_item_id=None,
            actor_user_id=31,
            created_at=NOW,
        ),
        replayed=replayed,
    )


class Stub:
    def __init__(self, replayed=False):
        self.calls = []
        self.replayed = replayed

    def receive(self, **kwargs):
        self.calls.append(kwargs)
        return example(self.replayed)


def auth(app, stub, role="manager"):
    app.dependency_overrides[get_current_principal] = lambda: SimpleNamespace(
        user=SimpleNamespace(id=31, role=role)
    )
    app.dependency_overrides[get_inventory_write_service] = lambda: stub


@pytest.mark.parametrize("role", ["inventory", "manager", "super_admin"])
def test_authorized_receipt_calls_service_with_typed_payload(app, role):
    stub = Stub()
    auth(app, stub, role)
    try:
        with TestClient(app) as client:
            r = client.post(
                ROOT,
                json={"quantity": "2", "batch_code": "lot-01"},
                headers={"Idempotency-Key": "receipt-0001"},
            )
        assert r.status_code == 201
        assert r.json()["data"]["batch"]["received_quantity"] == "2"
        assert r.json()["data"]["batch"]["batch_code"] == "LOT-01"
        assert r.json()["data"]["movement"]["movement_type"] == "receipt"
        assert r.headers["Cache-Control"] == "private, no-store"
        assert r.headers["Idempotent-Replayed"] == "false"
        assert len(stub.calls) == 1
        assert stub.calls[0]["payload"].quantity == Decimal("2")
        assert stub.calls[0]["idempotency_key"] == "receipt-0001"
        assert stub.calls[0]["variant_id"] == 8
    finally:
        app.dependency_overrides.clear()


def test_idempotent_replay_returns_http_200_and_flag(app):
    stub = Stub(replayed=True)
    auth(app, stub)
    try:
        with TestClient(app) as client:
            r = client.post(
                ROOT, json={"quantity": "2"}, headers={"Idempotency-Key": "receipt-0001"}
            )
        assert r.status_code == 200 and r.json()["data"]["replayed"] is True
        assert r.headers["Idempotent-Replayed"] == "true"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["customer", "support", "unknown"])
def test_forbidden_role_never_reaches_service(app, role):
    stub = Stub()
    auth(app, stub, role)
    try:
        with TestClient(app) as client:
            r = client.post(
                ROOT, json={"quantity": "2"}, headers={"Idempotency-Key": "receipt-0001"}
            )
        assert r.status_code == 403 and not stub.calls
        assert r.headers["Cache-Control"] == "private, no-store"
    finally:
        app.dependency_overrides.clear()


def test_unauthenticated_request_denied(app):
    app.dependency_overrides[get_session_service] = lambda: object()
    try:
        with TestClient(app) as client:
            r = client.post(
                ROOT, json={"quantity": "2"}, headers={"Idempotency-Key": "receipt-0001"}
            )
        assert r.status_code == 401
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "json_payload",
    [
        {"quantity": 0},
        {"quantity": -1},
        {"quantity": 1.25},
        {"quantity": "1.0001"},
        {"quantity": "2", "remaining_quantity": "4"},
        {"quantity": "2", "status": "closed"},
        {"quantity": "2", "batch_code": "a/b"},
    ],
)
def test_invalid_body_returns_422_without_service_call(app, json_payload):
    stub = Stub()
    auth(app, stub)
    try:
        with TestClient(app) as client:
            r = client.post(ROOT, json=json_payload, headers={"Idempotency-Key": "receipt-0001"})
        assert r.status_code == 422 and stub.calls == []
    finally:
        app.dependency_overrides.clear()


def test_route_exposes_only_receipt_no_unplanned_inventory_actions(client):
    paths = client.get("/openapi.json").json()["paths"]
    inv = {
        p: set(methods) for p, methods in paths.items() if p.startswith("/api/v1/admin/inventory")
    }
    baseline = {
        "/api/v1/admin/inventory/variants/{variant_id}/batches": {"post"},
        "/api/v1/admin/inventory/batches/{batch_id}/adjustments": {"post"},
        "/api/v1/admin/inventory/batches/{batch_id}/status": {"patch"},
    }
    for path, allowed in baseline.items():
        assert path in inv and allowed <= inv[path]
    assert inv["/api/v1/admin/inventory/variants/{variant_id}/batches"] >= {"post", "get"}
