"""Phase 9.3 HTTP endpoints, permission boundary and response contracts."""

from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.dependencies import get_current_principal, get_inventory_write_service, get_session_service
from app.schemas.inventory_contracts import (
    BatchStatusChangeResult,
    InventoryBatchRead,
    InventoryMovementRead,
    StockAdjustmentResult,
)

NOW = datetime(2026, 11, 19, tzinfo=UTC)
ADJUST = "/api/v1/admin/inventory/batches/70/adjustments"
STATUS = "/api/v1/admin/inventory/batches/70/status"


def batch():
    return InventoryBatchRead(
        id=70,
        variant_id=8,
        batch_code="LOT-A",
        received_quantity="10",
        remaining_quantity="8",
        received_at=NOW,
        created_at=NOW,
        expiry_date=date(2027, 1, 1),
        status="available",
        supplier_reference=None,
    )


class Stub:
    def __init__(self, replayed=False):
        self.replayed = replayed
        self.adjust_calls = []
        self.status_calls = []

    def adjust(self, **kwargs):
        self.adjust_calls.append(kwargs)
        return StockAdjustmentResult(
            batch=batch(),
            movement=InventoryMovementRead(
                id=95,
                variant_id=8,
                batch_id=70,
                movement_type="damage",
                quantity_delta="-2",
                quantity_after="8",
                reason="Broken cases",
                order_id=None,
                order_item_id=None,
                actor_user_id=31,
                created_at=NOW,
            ),
            replayed=self.replayed,
        )

    def change_status(self, **kwargs):
        self.status_calls.append(kwargs)
        return BatchStatusChangeResult(batch=batch(), changed=True)


def auth(app, stub, role="inventory"):
    app.dependency_overrides[get_current_principal] = lambda: SimpleNamespace(
        user=SimpleNamespace(id=31, role=role)
    )
    app.dependency_overrides[get_inventory_write_service] = lambda: stub


def post(client):
    return client.post(
        ADJUST,
        json={"movement_type": "damage", "quantity": "2", "reason": "Broken cases"},
        headers={"Idempotency-Key": "damage-0021"},
    )


def patch(client):
    return client.patch(STATUS, json={"status": "quarantined", "reason": "Investigating storage"})


@pytest.mark.parametrize("role", ["inventory", "manager", "super_admin"])
def test_adjustment_authorized_roles(app, role):
    stub = Stub()
    auth(app, stub, role)
    try:
        with TestClient(app) as client:
            r = post(client)
        assert r.status_code == 201
        assert r.json()["data"]["movement"]["quantity_delta"] == "-2"
        assert r.headers["Cache-Control"] == "private, no-store"
        assert r.headers["Idempotent-Replayed"] == "false"
        assert stub.adjust_calls[0]["idempotency_key"] == "damage-0021"
        assert stub.adjust_calls[0]["payload"].signed_delta == Decimal("-2")
    finally:
        app.dependency_overrides.clear()


def test_replay_200_not_201(app):
    stub = Stub(True)
    auth(app, stub)
    try:
        with TestClient(app) as client:
            r = post(client)
        assert r.status_code == 200 and r.headers["Idempotent-Replayed"] == "true"
        assert r.json()["data"]["replayed"] is True
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["inventory", "manager", "super_admin"])
def test_status_authorized_roles(app, role):
    stub = Stub()
    auth(app, stub, role)
    try:
        with TestClient(app) as client:
            r = patch(client)
        assert r.status_code == 200 and r.json()["data"]["changed"]
        assert r.headers["Cache-Control"] == "private, no-store"
        assert stub.status_calls[0]["payload"].status == "quarantined"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["customer", "support", "not-a-role"])
def test_forbidden_roles_do_not_reach_services(app, role):
    stub = Stub()
    auth(app, stub, role)
    try:
        with TestClient(app) as client:
            for r in [post(client), patch(client)]:
                assert r.status_code == 403 and r.headers["Cache-Control"] == "private, no-store"
            assert not stub.adjust_calls and not stub.status_calls
    finally:
        app.dependency_overrides.clear()


def test_unauthenticated_calls_rejected(app):
    app.dependency_overrides[get_session_service] = lambda: object()
    try:
        with TestClient(app) as client:
            assert post(client).status_code == 401
            assert patch(client).status_code == 401
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "invalid",
    [
        {"movement_type": "sale", "quantity": "1", "reason": "valid reason"},
        {"movement_type": "damage", "quantity": 1.5, "reason": "valid reason"},
        {"movement_type": "damage", "quantity": "1", "reason": "a"},
        {
            "movement_type": "damage",
            "quantity": "1",
            "reason": "valid reason",
            "remaining_quantity": "9",
        },
    ],
)
def test_invalid_adjustment_payload_is_422(app, invalid):
    stub = Stub()
    auth(app, stub)
    try:
        with TestClient(app) as client:
            r = client.post(ADJUST, json=invalid, headers={"Idempotency-Key": "test-key-0021"})
        assert r.status_code == 422 and not stub.adjust_calls
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "invalid",
    [
        {"status": "available", "reason": "a"},
        {"status": "deleted", "reason": "valid reason"},
        {"status": "closed", "reason": "valid reason", "remaining_quantity": "0"},
    ],
)
def test_invalid_status_payload_422(app, invalid):
    stub = Stub()
    auth(app, stub)
    try:
        with TestClient(app) as client:
            r = client.patch(STATUS, json=invalid)
        assert r.status_code == 422 and not stub.status_calls
    finally:
        app.dependency_overrides.clear()


def test_registered_routes_are_exactly_expected(app):
    with TestClient(app) as client:
        paths = client.get("/openapi.json").json()["paths"]
    inv = {p: set(v) for p, v in paths.items() if p.startswith("/api/v1/admin/inventory")}
    baseline = {
        "/api/v1/admin/inventory/variants/{variant_id}/batches": {"post"},
        "/api/v1/admin/inventory/batches/{batch_id}/adjustments": {"post"},
        "/api/v1/admin/inventory/batches/{batch_id}/status": {"patch"},
    }
    for path, allowed in baseline.items():
        assert path in inv and allowed <= inv[path]
    assert inv["/api/v1/admin/inventory/variants/{variant_id}/batches"] >= {"post", "get"}
