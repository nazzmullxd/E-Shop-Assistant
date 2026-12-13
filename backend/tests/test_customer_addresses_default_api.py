"""Phase 7 Part 6: deletion and explicit default-selection HTTP contracts."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.dependencies import (
    get_current_principal,
    get_customer_address_service,
    get_session_service,
)
from app.errors import ResourceNotFoundError


class FakeService:
    def __init__(self):
        self.deleted = []
        self.selected = []
        self.not_found = False

    def delete_own_address(self, *, principal, address_id):
        self.deleted.append((principal.user.id, address_id))
        if self.not_found:
            raise ResourceNotFoundError("Saved address")

    def select_own_default_address(self, *, principal, address_id):
        self.selected.append((principal.user.id, address_id))
        if self.not_found:
            raise ResourceNotFoundError("Saved address")
        return SimpleNamespace(
            id=address_id,
            user_id=principal.user.id,
            label="Home",
            recipient_name="Amina",
            phone="+8801700000000",
            address_line1="Private Street",
            address_line2=None,
            area=None,
            city="Dhaka",
            postal_code=None,
            delivery_instructions=None,
            is_default=True,
            created_at=datetime(2026, 11, 18, tzinfo=UTC),
            updated_at=datetime(2026, 11, 18, tzinfo=UTC),
        )


def setup_auth(app, service, *, role="customer"):
    app.dependency_overrides[get_current_principal] = lambda: SimpleNamespace(
        user=SimpleNamespace(id=17, role=role)
    )
    app.dependency_overrides[get_customer_address_service] = lambda: service


def test_delete_204_empty_response_and_private_headers(app):
    service = FakeService()
    setup_auth(app, service)
    with TestClient(app) as client:
        result = client.delete("/api/v1/customers/me/addresses/41")
    assert result.status_code == 204 and result.content == b""
    assert result.headers["cache-control"] == "private, no-store"
    assert result.headers["pragma"] == "no-cache"
    assert service.deleted == [(17, 41)]
    app.dependency_overrides.clear()


def test_set_default_put_returns_safe_address_and_private_headers(app):
    service = FakeService()
    setup_auth(app, service)
    with TestClient(app) as client:
        result = client.put("/api/v1/customers/me/addresses/42/default")
    assert result.status_code == 200
    assert result.json()["data"]["is_default"] is True
    assert result.json()["data"]["id"] == 42
    assert "user_id" not in result.json()["data"]
    assert "password_hash" not in str(result.json())
    assert result.headers["cache-control"] == "private, no-store"
    assert result.headers["pragma"] == "no-cache"
    assert service.selected == [(17, 42)]
    app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["support", "inventory", "manager", "super_admin"])
def test_staff_cannot_delete_or_select_default(app, role):
    service = FakeService()
    setup_auth(app, service, role=role)
    with TestClient(app) as client:
        delete = client.delete("/api/v1/customers/me/addresses/41")
        select = client.put("/api/v1/customers/me/addresses/42/default")
    assert delete.status_code == select.status_code == 403
    assert service.deleted == [] and service.selected == []
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "method,path",
    [
        ("delete", "/api/v1/customers/me/addresses/41"),
        ("put", "/api/v1/customers/me/addresses/42/default"),
    ],
)
def test_unknown_and_other_customer_ids_return_same_404(app, method, path):
    service = FakeService()
    service.not_found = True
    setup_auth(app, service)
    with TestClient(app) as client:
        unknown = getattr(client, method)(path.replace("41", "99999").replace("42", "99999"))
        foreign = getattr(client, method)(path)
    assert unknown.status_code == foreign.status_code == 404
    assert unknown.json()["error"]["code"] == foreign.json()["error"]["code"]
    assert unknown.json()["error"]["message"] == foreign.json()["error"]["message"]
    assert (
        unknown.headers["cache-control"] == foreign.headers["cache-control"] == "private, no-store"
    )
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "method,path",
    [
        ("delete", "/api/v1/customers/me/addresses/0"),
        ("put", "/api/v1/customers/me/addresses/-1/default"),
        ("delete", "/api/v1/customers/me/addresses/nan"),
    ],
)
def test_invalid_ids_rejected_before_service(app, method, path):
    service = FakeService()
    setup_auth(app, service)
    with TestClient(app) as client:
        result = getattr(client, method)(path)
    assert result.status_code == 422
    assert result.headers["cache-control"] == "private, no-store"
    assert service.deleted == service.selected == []
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "method,path",
    [
        ("delete", "/api/v1/customers/me/addresses/41"),
        ("put", "/api/v1/customers/me/addresses/41/default"),
    ],
)
def test_unauthenticated_requests_are_rejected(app, method, path):
    app.dependency_overrides[get_session_service] = lambda: object()
    with TestClient(app) as client:
        result = getattr(client, method)(path)
    assert result.status_code == 401
    assert result.headers["cache-control"] == "private, no-store"
    app.dependency_overrides.clear()


def test_openapi_contains_part_six_routes_and_no_body_requirements(client):
    result = client.get("/openapi.json")
    assert result.status_code == 200
    paths = result.json()["paths"]
    delete = paths["/api/v1/customers/me/addresses/{address_id}"]["delete"]
    select = paths["/api/v1/customers/me/addresses/{address_id}/default"]["put"]
    assert "204" in delete["responses"]
    assert "200" in select["responses"]
    assert "requestBody" not in delete and "requestBody" not in select
