"""Customer-only serviceability API, no-cache errors, and strict input contract."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.dependencies import (
    get_current_principal,
    get_customer_address_service,
    get_session_service,
)
from app.errors import ResourceNotFoundError
from app.services.delivery_serviceability import ServiceabilityResult


class FakeService:
    def __init__(self, result=None, missing=False):
        self.result = result or ServiceabilityResult(True, "SERVICEABLE", 8, "NORTH", "North Zone")
        self.missing = missing
        self.calls = []

    def check_draft_serviceability(self, *, principal, payload):
        self.calls.append(("draft", principal.user.id, payload.model_dump()))
        return self.result

    def check_saved_address_serviceability(self, *, principal, address_id):
        self.calls.append(("saved", principal.user.id, address_id))
        if self.missing:
            raise ResourceNotFoundError("Saved address")
        return self.result


def setup(app, service, role="customer"):
    app.dependency_overrides[get_current_principal] = lambda: SimpleNamespace(
        user=SimpleNamespace(id=17, role=role)
    )
    app.dependency_overrides[get_customer_address_service] = lambda: service


DRAFT = {"city": "Dhaka", "area": "Uttara", "postal_code": "1230"}


def test_draft_check_returns_zone_and_private_cache(app):
    fake = FakeService()
    setup(app, fake)
    with TestClient(app) as client:
        r = client.post("/api/v1/customers/me/addresses/serviceability", json=DRAFT)
    assert r.status_code == 200
    assert r.json() == {
        "data": {
            "serviceable": True,
            "reason": "SERVICEABLE",
            "delivery_zone": {"id": 8, "code": "NORTH", "name": "North Zone"},
        }
    }
    assert fake.calls == [("draft", 17, DRAFT)]
    assert r.headers["cache-control"] == "private, no-store"
    assert r.headers["pragma"] == "no-cache"
    app.dependency_overrides.clear()


def test_saved_check_uses_only_authenticated_customer_and_id(app):
    fake = FakeService()
    setup(app, fake)
    with TestClient(app) as client:
        r = client.get("/api/v1/customers/me/addresses/41/serviceability")
    assert r.status_code == 200
    assert fake.calls == [("saved", 17, 41)]
    assert "user_id" not in str(r.json())
    assert r.headers["cache-control"] == "private, no-store"
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "reason", ["OUTSIDE_DELIVERY_AREA", "COVERAGE_NOT_CONFIGURED", "AMBIGUOUS_COVERAGE"]
)
def test_unsuitable_address_returns_200_but_never_a_zone(app, reason):
    fake = FakeService(ServiceabilityResult(False, reason))
    setup(app, fake)
    with TestClient(app) as client:
        r = client.post("/api/v1/customers/me/addresses/serviceability", json=DRAFT)
    assert r.status_code == 200
    assert r.json()["data"] == {"serviceable": False, "reason": reason, "delivery_zone": None}
    app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["support", "inventory", "manager", "super_admin"])
def test_staff_cannot_check_draft_or_saved_addresses(app, role):
    fake = FakeService()
    setup(app, fake, role)
    with TestClient(app) as client:
        draft = client.post("/api/v1/customers/me/addresses/serviceability", json=DRAFT)
        saved = client.get("/api/v1/customers/me/addresses/41/serviceability")
    assert draft.status_code == saved.status_code == 403
    assert not fake.calls
    assert draft.headers["cache-control"] == saved.headers["cache-control"] == "private, no-store"
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/customers/me/addresses/41/serviceability",
        "/api/v1/customers/me/addresses/9999999/serviceability",
    ],
)
def test_foreign_and_unknown_address_return_same_404(app, path):
    fake = FakeService(missing=True)
    setup(app, fake)
    with TestClient(app) as client:
        r = client.get(path)
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    assert r.headers["cache-control"] == "private, no-store"
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"city": ""},
        {"city": "\n  "},
        {"city": None},
        {"city": "Dhaka", "user_id": 99},
        {"city": "Dhaka", "zone_id": 12},
        {"city": "Dhaka", "postal_code": "123!"},
        {"city": "Dhaka", "area": "\x00hidden"},
        {"city": "Dhaka", "postal_code": "a" * 21},
    ],
)
def test_invalid_or_privileged_draft_fields_are_rejected(app, payload):
    fake = FakeService()
    setup(app, fake)
    with TestClient(app) as client:
        r = client.post("/api/v1/customers/me/addresses/serviceability", json=payload)
    assert r.status_code == 422
    assert not fake.calls
    assert r.headers["cache-control"] == "private, no-store"
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "path,method",
    [
        ("/api/v1/customers/me/addresses/serviceability", "post"),
        ("/api/v1/customers/me/addresses/41/serviceability", "get"),
    ],
)
def test_authentication_is_required(app, path, method):
    app.dependency_overrides[get_session_service] = lambda: object()
    with TestClient(app) as client:
        r = getattr(client, method)(path, **({"json": DRAFT} if method == "post" else {}))
    assert r.status_code == 401
    assert r.headers["cache-control"] == "private, no-store"
    app.dependency_overrides.clear()


def test_openapi_contract_and_static_route_are_documented(client):
    paths = client.get("/openapi.json").json()["paths"]
    draft = paths["/api/v1/customers/me/addresses/serviceability"]["post"]
    saved = paths["/api/v1/customers/me/addresses/{address_id}/serviceability"]["get"]
    assert "requestBody" in draft
    assert "requestBody" not in saved
    assert "200" in draft["responses"]
    assert "200" in saved["responses"]
