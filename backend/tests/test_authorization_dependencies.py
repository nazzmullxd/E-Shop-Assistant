from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.core.exceptions import AppError, app_error_handler

from app.dependencies.authentication import get_current_principal
from app.dependencies.authorization import require_any_permission, require_permissions
from app.security.permissions import Permission


def make_principal(role: str):
    return SimpleNamespace(
        user=SimpleNamespace(id=41, full_name="Test User", role=role),
        session=SimpleNamespace(id=91, user_id=41),
        claims=SimpleNamespace(user_id=41, session_id=91, role=role),
    )


def make_client(role: str) -> TestClient:
    app = FastAPI()
    app.add_exception_handler(AppError, app_error_handler)
    app.dependency_overrides[get_current_principal] = lambda: make_principal(role)

    @app.get("/orders")
    def read_orders(
        principal=Depends(require_permissions(Permission.ORDERS_READ)),
    ):
        return {"user_id": principal.user.id, "role": principal.user.role}

    @app.get("/support-or-inventory")
    def read_support_or_inventory(
        principal=Depends(
            require_any_permission(
                Permission.SUPPORT_TICKETS_READ,
                Permission.INVENTORY_READ,
            )
        ),
    ):
        return {"role": principal.user.role}

    return TestClient(app)


def test_permission_dependency_allows_manager_orders_access() -> None:
    with make_client("manager") as client:
        response = client.get("/orders")
    assert response.status_code == 200
    assert response.json() == {"user_id": 41, "role": "manager"}


def test_permission_dependency_denies_inventory_orders_access() -> None:
    with make_client("inventory") as client:
        response = client.get("/orders")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "PERMISSION_DENIED"


def test_any_permission_dependency_allows_support_role() -> None:
    with make_client("support") as client:
        response = client.get("/support-or-inventory")
    assert response.status_code == 200


def test_any_permission_dependency_denies_customer_role() -> None:
    with make_client("customer") as client:
        response = client.get("/support-or-inventory")
    assert response.status_code == 403


def test_permission_dependencies_require_nonempty_policy() -> None:
    with pytest.raises(ValueError):
        require_permissions()
    with pytest.raises(ValueError):
        require_any_permission()
