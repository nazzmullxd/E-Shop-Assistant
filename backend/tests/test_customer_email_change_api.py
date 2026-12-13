from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.dependencies import (
    get_current_principal,
    get_customer_email_change_service,
    get_session_service,
)


class FakeCustomerEmailChangeService:
    def __init__(self):
        now = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
        self.user = SimpleNamespace(
            id=17,
            full_name="Amina Rahman",
            email="new@example.com",
            phone="+8801700000000",
            email_verified_at=now,
            phone_verified_at=None,
            created_at=now,
            updated_at=now,
            password_hash="never-return-this",
            role="customer",
        )
        self.request_calls = []
        self.verify_calls = []
        self.request_result = True
        self.revoked_session_count = 2

    def request_email_change(self, **kwargs):
        self.request_calls.append(kwargs)
        return self.request_result

    def verify_email_change(self, **kwargs):
        self.verify_calls.append(kwargs)
        return SimpleNamespace(user=self.user, revoked_session_count=self.revoked_session_count)


def install_customer_auth(app, *, role="customer", user_id=17):
    principal = SimpleNamespace(
        user=SimpleNamespace(id=user_id, role=role),
        session=SimpleNamespace(id=81),
    )
    app.dependency_overrides[get_current_principal] = lambda: principal


def test_customer_can_request_email_change_with_current_password(app):
    service = FakeCustomerEmailChangeService()
    install_customer_auth(app)
    app.dependency_overrides[get_customer_email_change_service] = lambda: service

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/customers/me/email-change",
            json={"new_email": "New.Customer@example.com", "current_password": "correct-password"},
        )

    assert response.status_code == 202
    assert "If the address is eligible" in response.json()["data"]["message"]
    assert "new.customer@example.com" not in response.text
    assert service.request_calls[0]["principal"].user.id == 17
    assert service.request_calls[0]["new_email"] == "new.customer@example.com"
    assert service.request_calls[0]["current_password"] == "correct-password"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["pragma"] == "no-cache"
    app.dependency_overrides.clear()


def test_customer_can_verify_email_change(app):
    service = FakeCustomerEmailChangeService()
    install_customer_auth(app)
    app.dependency_overrides[get_customer_email_change_service] = lambda: service

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/customers/me/email-change/verify",
            json={"token": "ec_" + "a" * 64},
        )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["profile"]["email"] == "new@example.com"
    assert "password_hash" not in data["profile"]
    assert "role" not in data["profile"]
    assert service.verify_calls[0]["principal"].user.id == 17
    assert service.verify_calls[0]["raw_token"] == "ec_" + "a" * 64
    assert response.headers["cache-control"] == "no-store"
    app.dependency_overrides.clear()


def test_staff_cannot_request_or_verify_customer_email_change(app):
    service = FakeCustomerEmailChangeService()
    install_customer_auth(app, role="manager")
    app.dependency_overrides[get_customer_email_change_service] = lambda: service

    with TestClient(app) as client:
        request_response = client.post(
            "/api/v1/customers/me/email-change",
            json={"new_email": "new@example.com", "current_password": "correct-password"},
        )
        verify_response = client.post(
            "/api/v1/customers/me/email-change/verify",
            json={"token": "ec_" + "a" * 64},
        )

    assert request_response.status_code == 403
    assert verify_response.status_code == 403
    assert service.request_calls == []
    assert service.verify_calls == []
    app.dependency_overrides.clear()


def test_email_change_request_rejects_extra_or_missing_fields(app):
    service = FakeCustomerEmailChangeService()
    install_customer_auth(app)
    app.dependency_overrides[get_customer_email_change_service] = lambda: service

    with TestClient(app) as client:
        missing_password = client.post(
            "/api/v1/customers/me/email-change", json={"new_email": "new@example.com"}
        )
        extra_field = client.post(
            "/api/v1/customers/me/email-change",
            json={
                "new_email": "new@example.com",
                "current_password": "password",
                "role": "manager",
            },
        )
        invalid_email = client.post(
            "/api/v1/customers/me/email-change",
            json={"new_email": "not-an-email", "current_password": "password"},
        )

    assert missing_password.status_code == 422
    assert extra_field.status_code == 422
    assert invalid_email.status_code == 422
    assert service.request_calls == []
    app.dependency_overrides.clear()


def test_email_change_verify_rejects_short_token(app):
    service = FakeCustomerEmailChangeService()
    install_customer_auth(app)
    app.dependency_overrides[get_customer_email_change_service] = lambda: service

    with TestClient(app) as client:
        response = client.post("/api/v1/customers/me/email-change/verify", json={"token": "short"})

    assert response.status_code == 422
    assert service.verify_calls == []
    app.dependency_overrides.clear()


def test_email_change_endpoints_require_authentication(app):
    app.dependency_overrides[get_session_service] = lambda: object()
    with TestClient(app) as client:
        request_response = client.post(
            "/api/v1/customers/me/email-change",
            json={"new_email": "new@example.com", "current_password": "correct-password"},
        )
        verify_response = client.post(
            "/api/v1/customers/me/email-change/verify", json={"token": "ec_" + "a" * 64}
        )
    assert request_response.status_code == 401
    assert verify_response.status_code == 401
    app.dependency_overrides.clear()


def test_openapi_documents_customer_email_change_endpoints(client):
    response = client.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "post" in paths["/api/v1/customers/me/email-change"]
    assert "post" in paths["/api/v1/customers/me/email-change/verify"]
