from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.dependencies.services import get_customer_registration_service
from app.services.errors import InvalidEmailVerificationTokenError
from app.services.registration import RegistrationResult


class FakeRegistrationService:
    def __init__(self, *, result=None, verify_error=None):
        self.result = result or RegistrationResult(
            email="customer@example.com",
            verification_token="ev_" + "t" * 64,
            account_created=True,
        )
        self.verify_error = verify_error
        self.calls = []

    def register(self, **kwargs):
        self.calls.append(("register", kwargs))
        return self.result

    def resend_verification(self, **kwargs):
        self.calls.append(("resend", kwargs))
        return self.result

    def verify_email(self, **kwargs):
        self.calls.append(("verify", kwargs))
        if self.verify_error:
            raise self.verify_error


@pytest.fixture
def install_registration_dependencies(app):  # type: ignore[no-untyped-def]
    def install(service):
        app.dependency_overrides[get_customer_registration_service] = lambda: service

    yield install
    app.dependency_overrides.pop(get_customer_registration_service, None)


def test_customer_registration_returns_generic_response_without_inline_email_delivery(
    client: TestClient, install_registration_dependencies
):
    service = FakeRegistrationService()
    install_registration_dependencies(service)

    response = client.post(
        "/api/v1/auth/customer/register",
        json={
            "full_name": "Example Customer",
            "email": "customer@example.com",
            "phone": "+8801700000000",
            "password": "correct-horse-battery-42",
        },
        headers={"origin": "http://localhost:3000"},
    )

    assert response.status_code == 202
    assert "verification link will be sent" in response.json()["data"]["message"]
    assert "ev_" not in response.text
    assert "password" not in response.text.lower()
    assert service.calls[0][0] == "register"
    assert service.calls[0][1]["email"] == "customer@example.com"


def test_customer_registration_rejects_client_supplied_role(
    client: TestClient, install_registration_dependencies
):
    service = FakeRegistrationService()
    install_registration_dependencies(service)

    response = client.post(
        "/api/v1/auth/customer/register",
        json={
            "full_name": "Customer",
            "email": "customer@example.com",
            "password": "correct-horse-battery-42",
            "role": "super_admin",
        },
    )
    assert response.status_code == 422
    assert not service.calls


def test_customer_registration_validates_password_length(
    client: TestClient, install_registration_dependencies
):
    service = FakeRegistrationService()
    install_registration_dependencies(service)
    response = client.post(
        "/api/v1/auth/customer/register",
        json={"full_name": "Customer", "email": "customer@example.com", "password": "short"},
    )
    assert response.status_code == 422


def test_verification_endpoint_consumes_token_and_sets_no_store_headers(
    client: TestClient, install_registration_dependencies
):
    service = FakeRegistrationService()
    install_registration_dependencies(service)
    response = client.post(
        "/api/v1/auth/email/verify",
        json={"token": "ev_" + "t" * 64},
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert service.calls[0][0] == "verify"
    assert service.calls[0][1]["raw_token"] == "ev_" + "t" * 64
    assert service.calls[0][1]["user_agent"] == "testclient"
    assert "request_id" in service.calls[0][1]


def test_invalid_verification_token_returns_generic_error(
    client: TestClient, install_registration_dependencies
):
    service = FakeRegistrationService(verify_error=InvalidEmailVerificationTokenError())
    install_registration_dependencies(service)
    response = client.post(
        "/api/v1/auth/email/verify",
        json={"token": "ev_" + "t" * 64},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_EMAIL_VERIFICATION_TOKEN"


def test_resend_verification_uses_generic_response_for_any_address(
    client: TestClient, install_registration_dependencies
):
    service = FakeRegistrationService(
        result=RegistrationResult("unknown@example.com", None, False)
    )
    install_registration_dependencies(service)
    response = client.post(
        "/api/v1/auth/email/resend-verification",
        json={"email": "unknown@example.com"},
    )
    assert response.status_code == 202
    assert response.json()["data"]["message"] == (
        "If the address is eligible, an email verification link will be sent."
    )


def test_registration_rejects_untrusted_origin(
    client: TestClient, install_registration_dependencies
):
    service = FakeRegistrationService()
    install_registration_dependencies(service)
    response = client.post(
        "/api/v1/auth/customer/register",
        json={
            "full_name": "Customer",
            "email": "customer@example.com",
            "password": "correct-horse-battery-42",
        },
        headers={"origin": "https://attacker.example"},
    )
    assert response.status_code == 403
    assert not service.calls


def test_registration_openapi_contains_customer_only_route(client: TestClient):
    schema = client.get("/openapi.json").json()
    operation = schema["paths"]["/api/v1/auth/customer/register"]["post"]
    assert operation["responses"]["202"]
    assert "role" not in str(operation.get("requestBody", {}))


def test_registration_rejects_passwords_over_character_limit(
    client: TestClient, install_registration_dependencies
):
    service = FakeRegistrationService()
    install_registration_dependencies(service)
    response = client.post(
        "/api/v1/auth/customer/register",
        json={
            "full_name": "Customer",
            "email": "customer@example.com",
            "password": "😀" * 129,
        },
    )
    assert response.status_code == 422
    assert not service.calls
