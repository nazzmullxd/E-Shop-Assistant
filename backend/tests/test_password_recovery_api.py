from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.dependencies import get_password_recovery_service
from app.errors import InvalidPasswordResetTokenError
from app.services.registration import PasswordResetCompleted, PasswordResetRequestResult


class FakePasswordRecoveryService:
    def __init__(self, *, request_result=None, reset_result=None, reset_error=None):
        self.request_result = request_result or PasswordResetRequestResult(
            email="customer@example.com", reset_token="pr_" + "t" * 64
        )
        self.reset_result = reset_result or PasswordResetCompleted(
            email="customer@example.com", revoked_sessions=2
        )
        self.reset_error = reset_error
        self.calls = []

    def request_reset(self, **kwargs):
        self.calls.append(("request", kwargs))
        return self.request_result

    def reset_password(self, **kwargs):
        self.calls.append(("reset", kwargs))
        if self.reset_error:
            raise self.reset_error
        return self.reset_result


@pytest.fixture
def install_password_recovery_dependencies(app):  # type: ignore[no-untyped-def]
    def install(service):
        app.dependency_overrides[get_password_recovery_service] = lambda: service

    yield install
    app.dependency_overrides.pop(get_password_recovery_service, None)


def test_forgot_password_returns_generic_accepted_response_without_inline_delivery(
    client: TestClient, install_password_recovery_dependencies
):
    service = FakePasswordRecoveryService()
    install_password_recovery_dependencies(service)

    response = client.post(
        "/api/v1/auth/password/forgot",
        json={"email": "customer@example.com"},
        headers={"origin": "http://localhost:3000"},
    )

    assert response.status_code == 202
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["data"]["message"] == (
        "If the address is registered and eligible, password reset instructions will be sent."
    )
    assert "pr_" not in response.text
    assert service.calls[0][0] == "request"
    assert service.calls[0][1]["email"] == "customer@example.com"
    assert service.calls[0][1]["user_agent"] == "testclient"
    assert "request_id" in service.calls[0][1]


def test_forgot_password_unknown_address_has_same_generic_response(
    client: TestClient, install_password_recovery_dependencies
):
    service = FakePasswordRecoveryService(
        request_result=PasswordResetRequestResult("unknown@example.com", None)
    )
    install_password_recovery_dependencies(service)

    response = client.post(
        "/api/v1/auth/password/forgot",
        json={"email": "unknown@example.com"},
    )

    assert response.status_code == 202
    assert response.json()["data"]["message"] == (
        "If the address is registered and eligible, password reset instructions will be sent."
    )


def test_reset_password_returns_success_and_queues_security_notice_transactionally(
    client: TestClient, install_password_recovery_dependencies
):
    service = FakePasswordRecoveryService()
    install_password_recovery_dependencies(service)

    response = client.post(
        "/api/v1/auth/password/reset",
        json={
            "token": "pr_" + "t" * 64,
            "new_password": "correct-horse-battery-42",
            "confirm_password": "correct-horse-battery-42",
        },
        headers={"origin": "http://localhost:3000"},
    )

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert "eshop_refresh" in response.headers.get("set-cookie", "")
    assert "pr_" not in response.text
    assert (
        "password" not in response.text.lower()
        or "password has been reset" in response.text.lower()
    )
    assert service.calls[0][0] == "reset"
    assert service.calls[0][1]["raw_token"] == "pr_" + "t" * 64
    assert service.calls[0][1]["new_password"] == "correct-horse-battery-42"
    assert service.calls[0][1]["user_agent"] == "testclient"
    assert "request_id" in service.calls[0][1]


def test_invalid_reset_token_returns_generic_error(
    client: TestClient, install_password_recovery_dependencies
):
    service = FakePasswordRecoveryService(reset_error=InvalidPasswordResetTokenError())
    install_password_recovery_dependencies(service)

    response = client.post(
        "/api/v1/auth/password/reset",
        json={
            "token": "pr_" + "x" * 64,
            "new_password": "correct-horse-battery-42",
            "confirm_password": "correct-horse-battery-42",
        },
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_PASSWORD_RESET_TOKEN"


def test_reset_password_rejects_mismatched_confirmation(
    client: TestClient, install_password_recovery_dependencies
):
    service = FakePasswordRecoveryService()
    install_password_recovery_dependencies(service)

    response = client.post(
        "/api/v1/auth/password/reset",
        json={
            "token": "pr_" + "x" * 64,
            "new_password": "correct-horse-battery-42",
            "confirm_password": "different-horse-battery-42",
        },
    )

    assert response.status_code == 422
    assert not service.calls


def test_password_recovery_rejects_untrusted_origin(
    client: TestClient, install_password_recovery_dependencies
):
    service = FakePasswordRecoveryService()
    install_password_recovery_dependencies(service)

    response = client.post(
        "/api/v1/auth/password/forgot",
        json={"email": "customer@example.com"},
        headers={"origin": "https://attacker.example"},
    )

    assert response.status_code == 403
    assert not service.calls


def test_password_recovery_openapi_documents_both_routes(client: TestClient):
    schema = client.get("/openapi.json").json()
    paths = schema["paths"]
    assert paths["/api/v1/auth/password/forgot"]["post"]["responses"]["202"]
    assert paths["/api/v1/auth/password/reset"]["post"]["responses"]["200"]
