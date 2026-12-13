from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.dependencies import get_current_principal, get_session_service


class FakeSessionHistoryService:
    def __init__(self) -> None:
        now = datetime.now(UTC)
        self.session = SimpleNamespace(
            id=81,
            user_id=12,
            created_at=now - timedelta(days=2),
            last_used_at=now - timedelta(minutes=1),
            expires_at=now + timedelta(days=20),
            revoked_at=None,
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64) AppleWebKit Chrome/130.0 Safari/537.36"
            ),
            ip_address="192.0.2.123",
        )
        self.list_calls = []
        self.revoke_calls = []
        self.revoke_other_calls = []

    def list_sessions(self, **kwargs):  # noqa: ANN003
        self.list_calls.append(kwargs)
        return SimpleNamespace(
            items=[self.session], total=1, page=kwargs["page"], page_size=kwargs["page_size"]
        )

    def revoke_session(self, **kwargs):  # noqa: ANN003
        self.revoke_calls.append(kwargs)
        return SimpleNamespace(revoked_count=1)

    def revoke_other_sessions(self, **kwargs):  # noqa: ANN003
        self.revoke_other_calls.append(kwargs)
        return SimpleNamespace(revoked_count=2)


@pytest.fixture
def install_session_history_dependencies(app):  # noqa: ANN001
    service = FakeSessionHistoryService()
    principal = SimpleNamespace(
        user=SimpleNamespace(id=12, role="customer"),
        session=SimpleNamespace(id=81, user_id=12),
        claims=SimpleNamespace(user_id=12, session_id=81, role="customer"),
    )
    app.dependency_overrides[get_session_service] = lambda: service
    app.dependency_overrides[get_current_principal] = lambda: principal
    yield service
    app.dependency_overrides.pop(get_session_service, None)
    app.dependency_overrides.pop(get_current_principal, None)


def test_session_history_returns_masked_ip_and_coarse_device_details(
    client: TestClient, install_session_history_dependencies
):
    service = install_session_history_dependencies
    response = client.get("/api/v1/auth/sessions?status=all&page=1&page_size=20")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    body = response.json()["data"]
    assert body["items"][0]["is_current"] is True
    assert body["items"][0]["status"] == "active"
    assert body["items"][0]["browser"] == "Chrome"
    assert body["items"][0]["platform"] == "Windows"
    assert body["items"][0]["device_type"] == "desktop"
    assert body["items"][0]["ip_address_masked"] == "192.0.2.0/24"
    assert "user_agent" not in body["items"][0]
    assert service.list_calls[0]["user_id"] == 12
    assert service.list_calls[0]["status_filter"] == "all"


def test_revoke_other_sessions_preserves_current_session(
    client: TestClient, install_session_history_dependencies
):
    service = install_session_history_dependencies
    response = client.post(
        "/api/v1/auth/sessions/revoke-others",
        headers={"origin": "http://localhost:3000"},
    )
    assert response.status_code == 200
    assert response.json()["data"]["revoked_count"] == 2
    assert service.revoke_other_calls[0]["user_id"] == 12
    assert service.revoke_other_calls[0]["current_session_id"] == 81


def test_revoke_other_sessions_rejects_untrusted_origin(
    client: TestClient, install_session_history_dependencies
):
    service = install_session_history_dependencies
    response = client.post(
        "/api/v1/auth/sessions/revoke-others",
        headers={"origin": "https://attacker.example"},
    )
    assert response.status_code == 403
    assert not service.revoke_other_calls


def test_revoke_current_session_clears_refresh_cookie(
    client: TestClient, install_session_history_dependencies
):
    service = install_session_history_dependencies
    response = client.delete(
        "/api/v1/auth/sessions/81",
        headers={"origin": "http://localhost:3000"},
    )
    assert response.status_code == 204
    assert service.revoke_calls[0]["user_id"] == 12
    assert service.revoke_calls[0]["session_id"] == 81
    assert "max-age=0" in response.headers["set-cookie"].lower()


def test_revoke_another_session_does_not_clear_current_cookie(
    client: TestClient, install_session_history_dependencies
):
    service = install_session_history_dependencies
    response = client.delete(
        "/api/v1/auth/sessions/55",
        headers={"origin": "http://localhost:3000"},
    )
    assert response.status_code == 204
    assert service.revoke_calls[0]["session_id"] == 55
    assert "set-cookie" not in response.headers
