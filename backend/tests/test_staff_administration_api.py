from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.dependencies.authentication import get_current_principal
from app.dependencies.services import get_staff_administration_service
from app.services.staff_administration import StaffOperationResult, StaffPage


class FakeStaffAdministrationService:
    def __init__(self, role="inventory"):
        now = datetime.now(UTC)
        self.staff = SimpleNamespace(
            id=20,
            full_name="Inventory Operator",
            username="inventory.operator",
            email="inventory@example.com",
            phone="+8801700000000",
            role=role,
            is_active=False,
            email_verified_at=None,
            created_at=now,
            updated_at=now,
        )
        self.calls = []
        self.invitation_token = "si_" + "i" * 64

    def list_staff(self, **kwargs):
        self.calls.append(("list", kwargs))
        return StaffPage(items=[self.staff], total=1, page=kwargs["page"], page_size=kwargs["page_size"])

    def create_staff(self, **kwargs):
        self.calls.append(("create", kwargs))
        return StaffOperationResult(staff=self.staff, invitation_token=self.invitation_token)

    def update_staff_role(self, **kwargs):
        self.calls.append(("role", kwargs))
        self.staff.role = kwargs["new_role"]
        return StaffOperationResult(staff=self.staff)

    def set_staff_active(self, **kwargs):
        self.calls.append(("status", kwargs))
        self.staff.is_active = kwargs["is_active"]
        return StaffOperationResult(staff=self.staff)

    def resend_invitation(self, **kwargs):
        self.calls.append(("resend", kwargs))
        return StaffOperationResult(staff=self.staff, invitation_token=self.invitation_token)

    def accept_invitation(self, **kwargs):
        self.calls.append(("accept", kwargs))
        return self.staff


def install_staff_dependencies(app, service, *, role="super_admin"):
    principal = SimpleNamespace(
        user=SimpleNamespace(id=7, full_name="Root Admin", role=role, is_active=True),
        session=SimpleNamespace(id=70, user_id=7),
        claims=SimpleNamespace(user_id=7, session_id=70, role=role),
    )
    app.dependency_overrides[get_current_principal] = lambda: principal
    app.dependency_overrides[get_staff_administration_service] = lambda: service


def clear_staff_dependencies(app):
    app.dependency_overrides.pop(get_current_principal, None)
    app.dependency_overrides.pop(get_staff_administration_service, None)


def test_super_admin_can_list_staff_with_filters(app, client: TestClient):
    service = FakeStaffAdministrationService()
    install_staff_dependencies(app, service)
    try:
        response = client.get(
            "/api/v1/admin/staff?page=2&page_size=10&role=inventory&is_active=false&q=operator",
            headers={"authorization": "Bearer valid"},
        )
    finally:
        clear_staff_dependencies(app)
    assert response.status_code == 200
    assert response.json()["data"]["items"][0]["role"] == "inventory"
    assert response.json()["data"]["pagination"]["total_items"] == 1
    assert service.calls[0][1] == {
        "actor_id": 7,
        "page": 2,
        "page_size": 10,
        "role": "inventory",
        "is_active": False,
        "search": "operator",
    }


def test_super_admin_can_create_staff_and_invitation_is_queued(app, client: TestClient):
    service = FakeStaffAdministrationService()
    app.state.settings.email_delivery_mode = "console"
    app.state.settings.email_outbox_enabled = True
    install_staff_dependencies(app, service)
    try:
        response = client.post(
            "/api/v1/admin/staff",
            json={
                "full_name": "Inventory Operator",
                "username": "Inventory.Operator",
                "email": "INVENTORY@example.com",
                "phone": "+8801700000000",
                "role": "inventory",
            },
            headers={"authorization": "Bearer valid"},
        )
    finally:
        clear_staff_dependencies(app)
    assert response.status_code == 201
    assert response.json()["data"]["staff"]["role"] == "inventory"
    assert response.json()["data"]["staff"]["is_active"] is False
    assert "si_" not in response.text
    assert "password_hash" not in response.text
    assert service.calls[0][0] == "create"
    assert service.calls[0][1]["username"] == "inventory.operator"


def test_staff_creation_is_denied_to_non_super_admin(app, client: TestClient):
    service = FakeStaffAdministrationService()
    app.state.settings.email_delivery_mode = "console"
    app.state.settings.email_outbox_enabled = True
    install_staff_dependencies(app, service, role="manager")
    try:
        response = client.post(
            "/api/v1/admin/staff",
            json={
                "full_name": "Support User",
                "username": "support.user",
                "email": "support@example.com",
                "role": "support",
            },
            headers={"authorization": "Bearer valid"},
        )
    finally:
        clear_staff_dependencies(app)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "PERMISSION_DENIED"
    assert not service.calls


def test_staff_creation_fails_closed_when_email_delivery_disabled(app, client: TestClient):
    service = FakeStaffAdministrationService()
    app.state.settings.email_delivery_mode = "disabled"
    app.state.settings.email_outbox_enabled = False
    install_staff_dependencies(app, service)
    try:
        response = client.post(
            "/api/v1/admin/staff",
            json={
                "full_name": "Support User",
                "username": "support.user",
                "email": "support@example.com",
                "role": "support",
            },
            headers={"authorization": "Bearer valid"},
        )
    finally:
        clear_staff_dependencies(app)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "STAFF_INVITATION_DELIVERY_UNAVAILABLE"
    assert not service.calls


def test_staff_creation_rejects_customer_role(app, client: TestClient):
    service = FakeStaffAdministrationService()
    app.state.settings.email_delivery_mode = "console"
    app.state.settings.email_outbox_enabled = True
    install_staff_dependencies(app, service)
    try:
        response = client.post(
            "/api/v1/admin/staff",
            json={
                "full_name": "Customer",
                "username": "customer.one",
                "email": "customer@example.com",
                "role": "customer",
            },
            headers={"authorization": "Bearer valid"},
        )
    finally:
        clear_staff_dependencies(app)
    assert response.status_code == 422
    assert not service.calls


def test_super_admin_can_change_staff_role(app, client: TestClient):
    service = FakeStaffAdministrationService()
    install_staff_dependencies(app, service)
    try:
        response = client.patch(
            "/api/v1/admin/staff/20/role",
            json={"role": "manager"},
            headers={"authorization": "Bearer valid"},
        )
    finally:
        clear_staff_dependencies(app)
    assert response.status_code == 200
    assert response.json()["data"]["staff"]["role"] == "manager"
    assert service.calls[0][0] == "role"


def test_super_admin_can_deactivate_staff(app, client: TestClient):
    service = FakeStaffAdministrationService()
    service.staff.is_active = True
    install_staff_dependencies(app, service)
    try:
        response = client.patch(
            "/api/v1/admin/staff/20/status",
            json={"is_active": False},
            headers={"authorization": "Bearer valid"},
        )
    finally:
        clear_staff_dependencies(app)
    assert response.status_code == 200
    assert response.json()["data"]["staff"]["is_active"] is False


def test_super_admin_can_resend_invitation(app, client: TestClient):
    service = FakeStaffAdministrationService()
    app.state.settings.email_delivery_mode = "console"
    app.state.settings.email_outbox_enabled = True
    install_staff_dependencies(app, service)
    try:
        response = client.post(
            "/api/v1/admin/staff/20/resend-invitation",
            headers={"authorization": "Bearer valid"},
        )
    finally:
        clear_staff_dependencies(app)
    assert response.status_code == 202


def test_staff_invitation_acceptance_is_public_and_does_not_return_token(app, client: TestClient):
    service = FakeStaffAdministrationService()
    app.dependency_overrides[get_staff_administration_service] = lambda: service
    try:
        response = client.post(
            "/api/v1/auth/staff/invitation/accept",
            json={
                "token": service.invitation_token,
                "new_password": "strong-initial-password-42",
                "confirm_password": "strong-initial-password-42",
            },
            headers={"origin": "http://localhost:3000"},
        )
    finally:
        clear_staff_dependencies(app)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert "si_" not in response.text
    assert service.calls[0][0] == "accept"
    assert service.calls[0][1]["raw_token"] == service.invitation_token
    assert service.calls[0][1]["new_password"] == "strong-initial-password-42"
    assert service.calls[0][1]["ip_address"] is None
    assert service.calls[0][1]["user_agent"] == "testclient"
    assert "request_id" in service.calls[0][1]


def test_staff_invitation_acceptance_rejects_mismatched_passwords(app, client: TestClient):
    service = FakeStaffAdministrationService()
    app.dependency_overrides[get_staff_administration_service] = lambda: service
    try:
        response = client.post(
            "/api/v1/auth/staff/invitation/accept",
            json={
                "token": service.invitation_token,
                "new_password": "strong-initial-password-42",
                "confirm_password": "different-password-123",
            },
        )
    finally:
        app.dependency_overrides.pop(get_staff_administration_service, None)
    assert response.status_code == 422
    assert not service.calls


def test_staff_routes_require_bearer_auth_and_invitation_accept_does_not(app, client: TestClient):
    schema = client.get("/openapi.json").json()
    admin_operation = schema["paths"]["/api/v1/admin/staff"]["get"]
    invite_operation = schema["paths"]["/api/v1/auth/staff/invitation/accept"]["post"]
    assert {"BearerAuth": []} in admin_operation["security"]
    assert "security" not in invite_operation
