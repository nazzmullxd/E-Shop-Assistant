from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.dependencies.services import get_login_service
from app.security.tokens import IssuedAccessToken, IssuedRefreshToken
from app.services.errors import AuthenticationFailedError
from app.services.authentication import LoginResult


class FakeLoginService:
    def __init__(self, *, role: str = "customer", error: Exception | None = None) -> None:
        self.role = role
        self.error = error
        self.calls: list[tuple[str, dict]] = []

    def _result(self) -> LoginResult:
        now = datetime.now(UTC)
        user = SimpleNamespace(
            id=12,
            full_name="Example User",
            email="example@example.com" if self.role == "customer" else None,
            role=self.role,
        )
        return LoginResult(
            user=user,  # type: ignore[arg-type]
            access_token=IssuedAccessToken(
                token="access-token-value",
                token_type="bearer",
                expires_in=900,
                expires_at=now + timedelta(minutes=15),
            ),
            refresh_token=IssuedRefreshToken(
                token="rt_" + "s" * 64,
                token_hash="b" * 64,
                expires_at=now + timedelta(days=30),
            ),
            password_change_recommended=False,
        )

    def customer_login(self, **kwargs):  # type: ignore[no-untyped-def]
        self.calls.append(("customer", kwargs))
        if self.error:
            raise self.error
        return self._result()

    def staff_login(self, **kwargs):  # type: ignore[no-untyped-def]
        self.calls.append(("staff", kwargs))
        if self.error:
            raise self.error
        return self._result()


@pytest.fixture
def install_login_service(app):  # type: ignore[no-untyped-def]
    def install(service: FakeLoginService) -> None:
        app.dependency_overrides[get_login_service] = lambda: service

    yield install
    app.dependency_overrides.pop(get_login_service, None)


def test_customer_login_sets_httponly_refresh_cookie_and_returns_access_token(
    client: TestClient, install_login_service
) -> None:  # type: ignore[no-untyped-def]
    service = FakeLoginService(role="customer")
    install_login_service(service)

    response = client.post(
        "/api/v1/auth/customer/login",
        json={"email": "example@example.com", "password": "correct-password"},
        headers={
            "user-agent": "API Test Browser",
            "origin": "http://localhost:3000",
        },
    )

    assert response.status_code == 200
    body = response.json()["data"]
    assert body["access_token"] == "access-token-value"
    assert body["token_type"] == "bearer"
    assert body["user"]["role"] == "customer"
    assert "refresh_token" not in body
    assert "rt_" not in response.text
    cookie = response.headers["set-cookie"]
    assert "eshop_refresh=" in cookie
    assert "httponly" in cookie.lower()
    assert "samesite=lax" in cookie.lower()
    assert "path=/api/v1/auth" in cookie.lower()
    assert "secure" not in cookie.lower()
    assert response.headers["cache-control"] == "no-store"
    assert service.calls[0][0] == "customer"
    assert service.calls[0][1]["email"] == "example@example.com"


def test_staff_login_uses_staff_endpoint_and_sets_refresh_cookie(
    client: TestClient, install_login_service
) -> None:  # type: ignore[no-untyped-def]
    service = FakeLoginService(role="inventory")
    install_login_service(service)

    response = client.post(
        "/api/v1/auth/staff/login",
        json={"username": " stock.operator ", "password": "correct-password"},
    )

    assert response.status_code == 200
    assert response.json()["data"]["user"]["role"] == "inventory"
    assert service.calls[0][0] == "staff"
    assert service.calls[0][1]["username"] == "stock.operator"
    assert "httponly" in response.headers["set-cookie"].lower()


def test_login_returns_generic_unauthorized_error(
    client: TestClient, install_login_service
) -> None:  # type: ignore[no-untyped-def]
    install_login_service(FakeLoginService(error=AuthenticationFailedError()))

    response = client.post(
        "/api/v1/auth/customer/login",
        json={"email": "missing@example.com", "password": "wrong-password"},
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert response.json()["error"]["message"] == "The supplied credentials are invalid."
    assert "set-cookie" not in response.headers


def test_customer_login_rejects_malformed_email(
    client: TestClient, install_login_service
) -> None:  # type: ignore[no-untyped-def]
    install_login_service(FakeLoginService(role="customer"))
    response = client.post(
        "/api/v1/auth/customer/login",
        json={"email": "not-an-email", "password": "password"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_login_rejects_unexpected_request_fields(
    client: TestClient, install_login_service
) -> None:  # type: ignore[no-untyped-def]
    install_login_service(FakeLoginService(role="customer"))
    response = client.post(
        "/api/v1/auth/customer/login",
        json={
            "email": "example@example.com",
            "password": "correct-password",
            "role": "super_admin",
        },
    )
    assert response.status_code == 422


def test_production_refresh_cookie_is_secure() -> None:
    from pydantic import SecretStr

    from app.core.config import Settings
    from app.main import create_app
    from app.dependencies.services import get_rate_limit_service

    production_settings = Settings(
        _env_file=None,
        app_env="production",
        auth_jwt_secret_key=SecretStr("production-test-secret-with-more-than-32-bytes"),
        email_delivery_mode="smtp",
        rate_limit_enabled=True,
        rate_limit_hmac_secret=SecretStr("production-rate-limit-test-secret-32-bytes"),
        smtp_host="smtp.example.com",
        smtp_from_email="no-reply@example.com",
        email_outbox_enabled=True,
        email_outbox_encryption_key=SecretStr("MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY"),
    )
    production_app = create_app(production_settings)
    production_app.dependency_overrides[get_login_service] = lambda: FakeLoginService(role="customer")
    production_app.dependency_overrides[get_rate_limit_service] = lambda: type(
        "NoOpRateLimiter", (), {"enforce": lambda self, rules, request_id=None: None}
    )()

    with TestClient(production_app) as production_client:
        response = production_client.post(
            "/api/v1/auth/customer/login",
            json={"email": "example@example.com", "password": "correct-password"},
        )

    assert response.status_code == 200
    assert "secure" in response.headers["set-cookie"].lower()


def test_login_rejects_unconfigured_browser_origin(
    client: TestClient, install_login_service
) -> None:  # type: ignore[no-untyped-def]
    service = FakeLoginService(role="customer")
    install_login_service(service)

    response = client.post(
        "/api/v1/auth/customer/login",
        json={"email": "example@example.com", "password": "correct-password"},
        headers={"origin": "https://attacker.example"},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ORIGIN_NOT_ALLOWED"
    assert service.calls == []
    assert "set-cookie" not in response.headers
