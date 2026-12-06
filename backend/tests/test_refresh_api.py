from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.dependencies.services import get_refresh_service
from app.security.tokens import IssuedAccessToken, IssuedRefreshToken
from app.services.errors import InvalidRefreshTokenError
from app.services.authentication import RefreshResult


class FakeRefreshService:
    def __init__(self, *, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[dict] = []

    def refresh(self, **kwargs):  # type: ignore[no-untyped-def]
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        now = datetime.now(UTC)
        user = SimpleNamespace(
            id=12,
            full_name="Example Customer",
            email="customer@example.com",
            role="customer",
        )
        return RefreshResult(
            user=user,  # type: ignore[arg-type]
            access_token=IssuedAccessToken(
                token="rotated-access-token",
                token_type="bearer",
                expires_in=900,
                expires_at=now + timedelta(minutes=15),
            ),
            refresh_token=IssuedRefreshToken(
                token="rt_rotated_" + "r" * 48,
                token_hash="c" * 64,
                expires_at=now + timedelta(days=30),
            ),
        )


@pytest.fixture
def install_refresh_service(app):  # type: ignore[no-untyped-def]
    def install(service: FakeRefreshService) -> None:
        app.dependency_overrides[get_refresh_service] = lambda: service

    yield install
    app.dependency_overrides.pop(get_refresh_service, None)


def test_refresh_requires_allowed_origin(client: TestClient, install_refresh_service) -> None:  # type: ignore[no-untyped-def]
    service = FakeRefreshService()
    install_refresh_service(service)
    response = client.post(
        "/api/v1/auth/refresh",
        headers={"cookie": "eshop_refresh=rt_original_" + "a" * 48},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ORIGIN_NOT_ALLOWED"
    assert service.calls == []


def test_refresh_rotates_cookie_and_returns_access_token(
    client: TestClient, install_refresh_service
) -> None:  # type: ignore[no-untyped-def]
    service = FakeRefreshService()
    install_refresh_service(service)
    response = client.post(
        "/api/v1/auth/refresh",
        headers={
            "cookie": "eshop_refresh=rt_original_" + "a" * 48,
            "origin": "http://localhost:3000",
        },
    )
    assert response.status_code == 200
    body = response.json()["data"]
    assert body["access_token"] == "rotated-access-token"
    assert body["user"]["role"] == "customer"
    assert "refresh_token" not in body
    cookie = response.headers["set-cookie"].lower()
    assert "eshop_refresh=rt_rotated_" in cookie
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "path=/api/v1/auth" in cookie
    assert response.headers["cache-control"] == "no-store"
    assert service.calls[0]["raw_refresh_token"] == "rt_original_" + "a" * 48


def test_invalid_refresh_clears_cookie_and_returns_generic_401(
    client: TestClient, install_refresh_service
) -> None:  # type: ignore[no-untyped-def]
    install_refresh_service(FakeRefreshService(error=InvalidRefreshTokenError()))
    response = client.post(
        "/api/v1/auth/refresh",
        headers={
            "cookie": "eshop_refresh=rt_invalid_" + "x" * 48,
            "origin": "http://localhost:3000",
        },
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_REFRESH_TOKEN"
    cleared_cookie = response.headers.get("set-cookie", "")
    assert "eshop_refresh=\"\"" in cleared_cookie
    assert "max-age=0" in cleared_cookie.lower()


def test_refresh_rejects_untrusted_origin(client: TestClient, install_refresh_service) -> None:  # type: ignore[no-untyped-def]
    service = FakeRefreshService()
    install_refresh_service(service)
    response = client.post(
        "/api/v1/auth/refresh",
        headers={
            "cookie": "eshop_refresh=rt_original_" + "a" * 48,
            "origin": "https://attacker.example",
        },
    )
    assert response.status_code == 403
    assert service.calls == []
