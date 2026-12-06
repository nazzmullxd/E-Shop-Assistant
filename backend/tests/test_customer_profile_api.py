from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.dependencies.authentication import get_current_principal
from app.dependencies.services import get_customer_profile_service, get_session_service
from app.services.errors import ResourceNotFoundError


class FakeCustomerProfileService:
    def __init__(self) -> None:
        now = datetime(2026, 11, 18, 10, 0, tzinfo=UTC)
        self.profile = SimpleNamespace(
            id=17,
            full_name="Amina Rahman",
            email="amina@example.com",
            phone="+8801700000000",
            email_verified_at=now,
            phone_verified_at=None,
            created_at=now,
            updated_at=now,
            password_hash="must-never-be-returned",
            role="customer",
            is_active=True,
        )
        self.raise_not_found = False
        self.called = False

    def get_own_profile(self, *, principal):  # type: ignore[no-untyped-def]
        self.called = True
        if self.raise_not_found:
            raise ResourceNotFoundError("Customer profile")
        return self.profile


def install_customer_auth(app, *, role: str = "customer", user_id: int = 17) -> None:  # type: ignore[no-untyped-def]
    principal = SimpleNamespace(user=SimpleNamespace(id=user_id, role=role))
    app.dependency_overrides[get_current_principal] = lambda: principal


def test_customer_can_retrieve_own_profile_without_sensitive_fields(app) -> None:  # type: ignore[no-untyped-def]
    service = FakeCustomerProfileService()
    install_customer_auth(app)
    app.dependency_overrides[get_customer_profile_service] = lambda: service

    with TestClient(app) as client:
        response = client.get("/api/v1/customers/me")

    assert response.status_code == 200
    body = response.json()
    assert body["data"]["id"] == 17
    assert body["data"]["full_name"] == "Amina Rahman"
    assert body["data"]["email"] == "amina@example.com"
    assert body["data"]["phone"] == "+8801700000000"
    assert "email_verified_at" in body["data"]
    assert "password_hash" not in body["data"]
    assert "role" not in body["data"]
    assert "is_active" not in body["data"]
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["pragma"] == "no-cache"
    assert service.called is True
    app.dependency_overrides.clear()


@pytest.mark.parametrize("staff_role", ["support", "inventory", "manager", "super_admin"])
def test_staff_cannot_use_customer_profile_endpoint(app, staff_role: str) -> None:  # type: ignore[no-untyped-def]
    service = FakeCustomerProfileService()
    install_customer_auth(app, role=staff_role)
    app.dependency_overrides[get_customer_profile_service] = lambda: service

    with TestClient(app) as client:
        response = client.get("/api/v1/customers/me")

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "PERMISSION_DENIED"
    assert service.called is False
    app.dependency_overrides.clear()


def test_missing_customer_profile_returns_not_found(app) -> None:  # type: ignore[no-untyped-def]
    service = FakeCustomerProfileService()
    service.raise_not_found = True
    install_customer_auth(app)
    app.dependency_overrides[get_customer_profile_service] = lambda: service

    with TestClient(app) as client:
        response = client.get("/api/v1/customers/me")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    app.dependency_overrides.clear()


def test_customer_profile_endpoint_requires_authentication(app) -> None:  # type: ignore[no-untyped-def]
    # Avoid constructing a real PostgreSQL engine: HTTPBearer must reject the
    # missing credentials before the session service is used.
    app.dependency_overrides[get_session_service] = lambda: object()
    with TestClient(app) as client:
        response = client.get("/api/v1/customers/me")

    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_openapi_documents_customer_profile_route(client: TestClient) -> None:
    response = client.get("/openapi.json")

    assert response.status_code == 200
    path = response.json()["paths"]["/api/v1/customers/me"]
    assert "get" in path
    assert path["get"]["tags"] == ["Customer Account"]


def test_customer_profile_ignores_caller_supplied_user_id(app) -> None:  # type: ignore[no-untyped-def]
    service = FakeCustomerProfileService()
    install_customer_auth(app, user_id=17)
    app.dependency_overrides[get_customer_profile_service] = lambda: service

    with TestClient(app) as client:
        response = client.get("/api/v1/customers/me", params={"user_id": 999})

    assert response.status_code == 200
    assert response.json()["data"]["id"] == 17
    app.dependency_overrides.clear()


def test_customer_can_update_own_name_and_phone(app) -> None:  # type: ignore[no-untyped-def]
    service = FakeCustomerProfileService()

    def update_profile(*, principal, updates):  # type: ignore[no-untyped-def]
        assert principal.user.id == 17
        if "full_name" in updates:
            service.profile.full_name = updates["full_name"]
        if "phone" in updates:
            service.profile.phone = updates["phone"]
        service.profile.updated_at = datetime(2026, 11, 18, 11, 0, tzinfo=UTC)
        return service.profile

    service.update_own_profile = update_profile
    install_customer_auth(app)
    app.dependency_overrides[get_customer_profile_service] = lambda: service

    with TestClient(app) as client:
        response = client.patch(
            "/api/v1/customers/me",
            json={"full_name": "  Amina   Rahman ", "phone": "+880 1700-000-000"},
        )

    assert response.status_code == 200
    body = response.json()["data"]
    assert body["id"] == 17
    assert body["full_name"] == "Amina Rahman"
    assert body["phone"] == "+8801700000000"
    assert "password_hash" not in body
    assert "role" not in body
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["pragma"] == "no-cache"
    app.dependency_overrides.clear()


def test_customer_can_clear_phone_with_explicit_null(app) -> None:  # type: ignore[no-untyped-def]
    service = FakeCustomerProfileService()

    def update_profile(*, principal, updates):  # type: ignore[no-untyped-def]
        assert updates == {"phone": None}
        service.profile.phone = None
        service.profile.phone_verified_at = None
        return service.profile

    service.update_own_profile = update_profile
    install_customer_auth(app)
    app.dependency_overrides[get_customer_profile_service] = lambda: service

    with TestClient(app) as client:
        response = client.patch("/api/v1/customers/me", json={"phone": None})

    assert response.status_code == 200
    assert response.json()["data"]["phone"] is None
    assert response.json()["data"]["phone_verified_at"] is None
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"full_name": None},
        {"full_name": "   "},
        {"phone": "not-a-phone"},
        {"phone": "123"},
        {"email": "new@example.com"},
        {"role": "manager"},
        {"is_active": False},
        {"phone": ""},
    ],
)
def test_customer_profile_update_rejects_invalid_or_non_editable_fields(app, payload) -> None:  # type: ignore[no-untyped-def]
    service = FakeCustomerProfileService()
    install_customer_auth(app)
    app.dependency_overrides[get_customer_profile_service] = lambda: service

    with TestClient(app) as client:
        response = client.patch("/api/v1/customers/me", json=payload)

    assert response.status_code == 422
    assert service.called is False
    app.dependency_overrides.clear()


def test_staff_cannot_update_customer_profile(app) -> None:  # type: ignore[no-untyped-def]
    service = FakeCustomerProfileService()
    install_customer_auth(app, role="manager")
    app.dependency_overrides[get_customer_profile_service] = lambda: service

    with TestClient(app) as client:
        response = client.patch("/api/v1/customers/me", json={"full_name": "Changed"})

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "PERMISSION_DENIED"
    assert service.called is False
    app.dependency_overrides.clear()


def test_customer_profile_update_requires_authentication(app) -> None:  # type: ignore[no-untyped-def]
    app.dependency_overrides[get_session_service] = lambda: object()
    with TestClient(app) as client:
        response = client.patch("/api/v1/customers/me", json={"full_name": "Amina"})
    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_openapi_documents_customer_profile_patch(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    path = response.json()["paths"]["/api/v1/customers/me"]
    assert "patch" in path
    assert path["patch"]["requestBody"]["required"] is True
