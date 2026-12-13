from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.dependencies import get_current_principal, get_management_agent_service
from app.schemas.agent import ManagementAgentResponse


@pytest.mark.parametrize(
    "role,status",
    [
        ("support", 200),
        ("manager", 200),
        ("super_admin", 200),
        ("inventory", 403),
        ("customer", 403),
    ],
)
def test_support_agent_endpoint_enforces_existing_role_permissions(app, client, role, status):
    principal = SimpleNamespace(user=SimpleNamespace(id=44, role=role))
    service = Mock()
    service.reply_support.return_value = ManagementAgentResponse(
        answer="No matching requests.",
        response_mode="grounded_fallback",
        provider_status="unconfigured",
        tools_used=["support_queue"],
        records=[],
        total_records=0,
    )
    app.dependency_overrides[get_current_principal] = lambda: principal
    app.dependency_overrides[get_management_agent_service] = lambda: service
    try:
        response = client.post(
            "/api/v1/admin/assistant/support-message", json={"message": "Show open requests"}
        )
        assert response.status_code == status
        if status == 200:
            service.reply_support.assert_called_once_with(
                principal=principal, message="Show open requests"
            )
            assert response.headers["cache-control"] == "private, no-store"
            assert response.json()["tools_used"] == ["support_queue"]
        else:
            service.reply_support.assert_not_called()
        service.reply.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_support_agent_endpoint_requires_authentication(app, client):
    service = Mock()
    app.dependency_overrides[get_management_agent_service] = lambda: service
    try:
        response = client.post(
            "/api/v1/admin/assistant/support-message", json={"message": "Show open requests"}
        )
        assert response.status_code == 401
        service.reply_support.assert_not_called()
    finally:
        app.dependency_overrides.clear()
