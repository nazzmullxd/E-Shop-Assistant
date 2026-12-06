from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.dependencies.authentication import get_current_principal
from app.dependencies.services import get_unit_of_work


class FakeAuditRepository:
    def __init__(self) -> None:
        self.calls = []

    def list_authentication_events(self, **kwargs):  # noqa: ANN003
        self.calls.append(kwargs)
        return [
            SimpleNamespace(
                id=901,
                actor_user_id=12,
                action="auth.login.succeeded",
                entity_id="81",
                ip_address="192.0.2.123",
                after_data={
                    "outcome": "success",
                    "role": "super_admin",
                    "email": "should-not-be-returned@example.com",
                    "client": {"browser": "Chrome", "raw_user_agent": "fingerprint"},
                },
                created_at=datetime.now(UTC),
            )
        ], 1


class FakeUow:
    def __init__(self) -> None:
        self.audit_logs = FakeAuditRepository()


@pytest.fixture
def install_audit_dependencies(app):  # noqa: ANN001
    uow = FakeUow()
    principal = SimpleNamespace(
        user=SimpleNamespace(id=1, role="super_admin"),
        session=SimpleNamespace(id=1),
        claims=SimpleNamespace(user_id=1, session_id=1, role="super_admin"),
    )
    app.dependency_overrides[get_unit_of_work] = lambda: uow
    app.dependency_overrides[get_current_principal] = lambda: principal
    yield uow
    app.dependency_overrides.pop(get_unit_of_work, None)
    app.dependency_overrides.pop(get_current_principal, None)


def test_super_admin_can_read_paginated_authentication_events(
    client: TestClient, install_audit_dependencies
):
    uow = install_audit_dependencies
    response = client.get(
        "/api/v1/admin/auth-events?page=1&page_size=25&action=auth.login.succeeded"
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    event = response.json()["data"]["items"][0]
    assert event["action"] == "auth.login.succeeded"
    assert event["ip_address_masked"] == "192.0.2.0/24"
    assert event["metadata"]["outcome"] == "success"
    assert "192.0.2.123" not in response.text
    assert "should-not-be-returned@example.com" not in response.text
    assert "fingerprint" not in response.text
    assert uow.audit_logs.calls[0]["action"] == "auth.login.succeeded"


def test_manager_cannot_read_authentication_events(app, client: TestClient):
    principal = SimpleNamespace(
        user=SimpleNamespace(id=2, role="manager"),
        session=SimpleNamespace(id=2),
        claims=SimpleNamespace(user_id=2, session_id=2, role="manager"),
    )
    app.dependency_overrides[get_current_principal] = lambda: principal
    try:
        response = client.get("/api/v1/admin/auth-events")
    finally:
        app.dependency_overrides.pop(get_current_principal, None)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "PERMISSION_DENIED"


def test_authentication_audit_openapi_declares_bearer_security(client: TestClient):
    schema = client.get("/openapi.json").json()
    operation = schema["paths"]["/api/v1/admin/auth-events"]["get"]
    assert {"BearerAuth": []} in operation["security"]
