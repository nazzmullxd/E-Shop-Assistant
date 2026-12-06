from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.dependencies.services import get_session_service
from app.services.errors import AuthenticationRequiredError


class FakeSessionService:
    def __init__(self, *, auth_error: Exception | None = None) -> None:
        self.auth_error = auth_error
        self.authenticate_calls: list[dict] = []
        self.logout_calls: list[dict] = []
        self.logout_all_calls: list[dict] = []
        self.user = SimpleNamespace(
            id=12,
            full_name="Example Customer",
            email="customer@example.com",
            role="customer",
        )
        self.session = SimpleNamespace(id=81, user_id=12)
        self.claims = SimpleNamespace(user_id=12, session_id=81, role="customer")
        self.principal = SimpleNamespace(user=self.user, session=self.session, claims=self.claims)

    def authenticate_access_token(self, **kwargs):  # type: ignore[no-untyped-def]
        self.authenticate_calls.append(kwargs)
        if self.auth_error:
            raise self.auth_error
        return self.principal

    def logout_by_refresh_token(self, **kwargs):  # type: ignore[no-untyped-def]
        self.logout_calls.append(kwargs)
        return SimpleNamespace(revoked_count=1)

    def logout_all_sessions(self, **kwargs):  # type: ignore[no-untyped-def]
        self.logout_all_calls.append(kwargs)
        return SimpleNamespace(revoked_count=3)


@pytest.fixture
def install_session_service(app):  # type: ignore[no-untyped-def]
    def install(service: FakeSessionService) -> None:
        app.dependency_overrides[get_session_service] = lambda: service

    yield install
    app.dependency_overrides.pop(get_session_service, None)


def test_current_account_requires_bearer_token(
    client: TestClient, install_session_service
) -> None:  # type: ignore[no-untyped-def]
    service = FakeSessionService()
    install_session_service(service)
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert service.authenticate_calls == []


def test_current_account_returns_db_authoritative_user(
    client: TestClient, install_session_service
) -> None:  # type: ignore[no-untyped-def]
    service = FakeSessionService()
    install_session_service(service)
    response = client.get("/api/v1/auth/me", headers={"authorization": "Bearer signed-token"})
    assert response.status_code == 200
    assert response.json()["data"]["id"] == 12
    assert response.json()["data"]["role"] == "customer"
    assert response.headers["cache-control"] == "private, no-store"
    assert service.authenticate_calls == [{"encoded_token": "signed-token"}]


def test_current_account_rejects_revoked_or_invalid_session(
    client: TestClient, install_session_service
) -> None:  # type: ignore[no-untyped-def]
    service = FakeSessionService(auth_error=AuthenticationRequiredError())
    install_session_service(service)
    response = client.get("/api/v1/auth/me", headers={"authorization": "Bearer invalid-token"})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_logout_requires_allowed_origin(
    client: TestClient, install_session_service
) -> None:  # type: ignore[no-untyped-def]
    service = FakeSessionService()
    install_session_service(service)
    response = client.post(
        "/api/v1/auth/logout",
        headers={"cookie": "eshop_refresh=rt_example_" + "x" * 48},
    )
    assert response.status_code == 403
    assert service.logout_calls == []


def test_logout_revokes_cookie_session_and_clears_cookie(
    client: TestClient, install_session_service
) -> None:  # type: ignore[no-untyped-def]
    service = FakeSessionService()
    install_session_service(service)
    raw = "rt_example_logout_" + "x" * 48
    response = client.post(
        "/api/v1/auth/logout",
        headers={"cookie": f"eshop_refresh={raw}", "origin": "http://localhost:3000"},
    )
    assert response.status_code == 204
    assert response.content == b""
    assert service.logout_calls[0]["raw_refresh_token"] == raw
    assert service.logout_calls[0]["user_agent"] == "testclient"
    assert "request_id" in service.logout_calls[0]
    cookie = response.headers["set-cookie"].lower()
    assert "eshop_refresh=\"\"" in cookie
    assert "max-age=0" in cookie
    assert "httponly" in cookie
    assert "path=/api/v1/auth" in cookie
    assert response.headers["cache-control"] == "no-store"


def test_logout_clears_cookie_even_when_no_refresh_cookie_is_present(
    client: TestClient, install_session_service
) -> None:  # type: ignore[no-untyped-def]
    service = FakeSessionService()
    install_session_service(service)
    response = client.post("/api/v1/auth/logout", headers={"origin": "http://localhost:3000"})
    assert response.status_code == 204
    assert service.logout_calls[0]["raw_refresh_token"] is None
    assert service.logout_calls[0]["user_agent"] == "testclient"
    assert "max-age=0" in response.headers["set-cookie"].lower()


def test_logout_all_requires_authenticated_bearer_and_allowed_origin(
    client: TestClient, install_session_service
) -> None:  # type: ignore[no-untyped-def]
    service = FakeSessionService()
    install_session_service(service)
    response = client.post(
        "/api/v1/auth/logout-all",
        headers={"authorization": "Bearer signed-token", "origin": "https://attacker.example"},
    )
    assert response.status_code == 403
    assert service.authenticate_calls == [{"encoded_token": "signed-token"}]
    assert service.logout_all_calls == []


def test_logout_all_revokes_all_user_sessions_and_clears_cookie(
    client: TestClient, install_session_service
) -> None:  # type: ignore[no-untyped-def]
    service = FakeSessionService()
    install_session_service(service)
    response = client.post(
        "/api/v1/auth/logout-all",
        headers={
            "authorization": "Bearer signed-token",
            "origin": "http://localhost:3000",
            "cookie": "eshop_refresh=rt_example_" + "x" * 48,
        },
    )
    assert response.status_code == 204
    assert service.logout_all_calls[0]["user_id"] == 12
    assert service.logout_all_calls[0]["current_session_id"] == 81
    assert service.logout_all_calls[0]["user_agent"] == "testclient"
    assert "max-age=0" in response.headers["set-cookie"].lower()


def test_logout_all_requires_bearer_token(
    client: TestClient, install_session_service
) -> None:  # type: ignore[no-untyped-def]
    service = FakeSessionService()
    install_session_service(service)
    response = client.post(
        "/api/v1/auth/logout-all",
        headers={"origin": "http://localhost:3000"},
    )
    assert response.status_code == 401
    assert service.logout_all_calls == []


def test_current_account_openapi_declares_bearer_security(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    operation = schema["paths"]["/api/v1/auth/me"]["get"]
    assert {"BearerAuth": []} in operation["security"]
    assert schema["components"]["securitySchemes"]["BearerAuth"]["scheme"] == "bearer"
