from __future__ import annotations

from types import SimpleNamespace

from app.dependencies import get_session_service


class FakePermissionSessionService:
    def __init__(self, role: str) -> None:
        self.principal = SimpleNamespace(
            user=SimpleNamespace(
                id=77, full_name="Permission Test", email="test@example.com", role=role
            ),
            session=SimpleNamespace(id=88, user_id=77),
            claims=SimpleNamespace(user_id=77, session_id=88, role=role),
        )

    def authenticate_access_token(self, **kwargs):  # type: ignore[no-untyped-def]
        assert kwargs == {"encoded_token": "valid-test-token"}
        return self.principal


def test_current_permissions_endpoint_returns_role_permissions_without_cache(
    app,
    client,  # type: ignore[no-untyped-def]
) -> None:
    app.dependency_overrides[get_session_service] = lambda: FakePermissionSessionService(
        "inventory"
    )
    try:
        response = client.get(
            "/api/v1/auth/permissions",
            headers={"authorization": "Bearer valid-test-token"},
        )
    finally:
        app.dependency_overrides.pop(get_session_service, None)

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["role"] == "inventory"
    assert "inventory.adjust" in payload["permissions"]
    assert "payments.read" not in payload["permissions"]
    assert payload["permissions"] == sorted(payload["permissions"])
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["pragma"] == "no-cache"


def test_current_permissions_endpoint_requires_authentication(app, client) -> None:  # type: ignore[no-untyped-def]
    app.dependency_overrides[get_session_service] = lambda: FakePermissionSessionService("customer")
    try:
        response = client.get("/api/v1/auth/permissions")
    finally:
        app.dependency_overrides.pop(get_session_service, None)
    assert response.status_code == 401


def test_current_permissions_openapi_declares_bearer_security(client) -> None:  # type: ignore[no-untyped-def]
    schema = client.get("/openapi.json").json()
    operation = schema["paths"]["/api/v1/auth/permissions"]["get"]
    assert {"BearerAuth": []} in operation["security"]
