"""Part 5: HTTP contract and permissions for customer address writes."""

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


def sample_address(address_id=41):
    return SimpleNamespace(
        id=address_id,
        user_id=17,
        label="Home",
        recipient_name="Amina Rahman",
        phone="+8801700000000",
        address_line1="House 12, Road 4",
        address_line2=None,
        area="Uttara",
        city="Dhaka",
        postal_code="1230",
        delivery_instructions=None,
        is_default=True,
        created_at=datetime(2026, 11, 18, tzinfo=UTC),
        updated_at=datetime(2026, 11, 18, tzinfo=UTC),
    )


class FakeService:
    def __init__(self):
        self.created = []
        self.updated = []
        self.not_found = False

    def create_own_address(self, *, principal, payload):
        self.created.append((principal.user.id, payload))
        return sample_address()

    def update_own_address(self, *, principal, address_id, payload):
        self.updated.append((principal.user.id, address_id, payload))
        if self.not_found:
            raise ResourceNotFoundError("Saved address")
        address = sample_address(address_id)
        for key, value in payload.model_dump(exclude_unset=True).items():
            setattr(address, key, value)
        return address


def setup_auth(app, service, *, role="customer"):
    app.dependency_overrides[get_current_principal] = lambda: SimpleNamespace(
        user=SimpleNamespace(id=17, role=role)
    )
    app.dependency_overrides[get_customer_address_service] = lambda: service


def payload():
    return {
        "label": "Home",
        "recipient_name": "Amina Rahman",
        "phone": "+8801700000000",
        "address_line1": "House 12, Road 4",
        "city": "Dhaka",
        "area": "Uttara",
    }


def test_create_returns_201_and_location_and_private_headers(app):
    service = FakeService()
    setup_auth(app, service)
    with TestClient(app) as client:
        response = client.post("/api/v1/customers/me/addresses", json=payload())
    assert response.status_code == 201
    assert response.headers["location"] == "/api/v1/customers/me/addresses/41"
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json()["data"]["city"] == "Dhaka"
    assert "user_id" not in response.json()["data"]
    assert service.created[0][0] == 17
    app.dependency_overrides.clear()


def test_partial_update_returns_200_and_private_headers(app):
    service = FakeService()
    setup_auth(app, service)
    with TestClient(app) as client:
        response = client.patch("/api/v1/customers/me/addresses/41", json={"city": "Chattogram"})
    assert response.status_code == 200
    assert response.json()["data"]["city"] == "Chattogram"
    assert service.updated[0][0:2] == (17, 41)
    assert response.headers["cache-control"] == "private, no-store"
    app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["support", "inventory", "manager", "super_admin"])
def test_staff_cannot_create_or_update(app, role):
    service = FakeService()
    setup_auth(app, service, role=role)
    with TestClient(app) as client:
        create = client.post("/api/v1/customers/me/addresses", json=payload())
        update = client.patch("/api/v1/customers/me/addresses/41", json={"city": "Dhaka"})
    assert create.status_code == 403 and update.status_code == 403
    assert service.created == [] and service.updated == []
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "method,path,data",
    [
        ("post", "/api/v1/customers/me/addresses", {**payload(), "user_id": 55}),
        ("post", "/api/v1/customers/me/addresses", {**payload(), "role": "manager"}),
        ("post", "/api/v1/customers/me/addresses", {**payload(), "phone": "invalid"}),
        ("patch", "/api/v1/customers/me/addresses/41", {}),
        ("patch", "/api/v1/customers/me/addresses/41", {"is_default": True}),
        ("patch", "/api/v1/customers/me/addresses/41", {"city": None}),
    ],
)
def test_reject_invalid_or_privileged_fields(app, method, path, data):
    service = FakeService()
    setup_auth(app, service)
    with TestClient(app) as client:
        response = getattr(client, method)(path, json=data)
    assert response.status_code == 422
    assert service.created == [] and service.updated == []
    app.dependency_overrides.clear()


def test_unknown_and_other_customer_addresses_get_same_404(app):
    service = FakeService()
    service.not_found = True
    setup_auth(app, service)
    with TestClient(app) as client:
        r1 = client.patch("/api/v1/customers/me/addresses/41", json={"city": "Dhaka"})
        r2 = client.patch("/api/v1/customers/me/addresses/100000", json={"city": "Dhaka"})
    assert r1.status_code == r2.status_code == 404
    assert r1.json()["error"]["code"] == r2.json()["error"]["code"]
    app.dependency_overrides.clear()


def test_requires_authentication(app):
    app.dependency_overrides[get_session_service] = lambda: object()
    with TestClient(app) as client:
        response = client.post("/api/v1/customers/me/addresses", json=payload())
    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_openapi_documents_write_routes(client):
    response = client.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "post" in paths["/api/v1/customers/me/addresses"]
    assert "patch" in paths["/api/v1/customers/me/addresses/{address_id}"]
