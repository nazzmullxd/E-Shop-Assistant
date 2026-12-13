"""Phase 8 Part 2 HTTP permission, validation, and category response coverage."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.dependencies import (
    get_category_administration_service,
    get_current_principal,
    get_session_service,
)
from app.errors import ResourceNotFoundError

NOW = datetime(2026, 11, 18, tzinfo=UTC)


def item(category_id=10):
    return SimpleNamespace(
        id=category_id,
        parent_id=None,
        name="Fresh",
        slug="fresh",
        description=None,
        image_url=None,
        sort_order=0,
        is_featured=False,
        is_active=False,
        created_at=NOW,
        updated_at=NOW,
    )


class FakeService:
    def __init__(self):
        self.calls = []
        self.not_found = False

    def list_categories(self, **kwargs):
        self.calls.append(("list", kwargs))
        return SimpleNamespace(
            items=[item()], total=1, page=kwargs["page"], page_size=kwargs["page_size"]
        )

    def get_category(self, **kwargs):
        self.calls.append(("get", kwargs))
        if self.not_found:
            raise ResourceNotFoundError("Category")
        return item(kwargs["category_id"])

    def create_category(self, **kwargs):
        self.calls.append(("create", kwargs))
        return item()

    def update_category(self, **kwargs):
        self.calls.append(("update", kwargs))
        return item(kwargs["category_id"])


def auth(app, service, role="manager"):
    app.dependency_overrides[get_current_principal] = lambda: SimpleNamespace(
        user=SimpleNamespace(id=9, role=role)
    )
    app.dependency_overrides[get_category_administration_service] = lambda: service


@pytest.mark.parametrize("role", ["support", "inventory", "manager", "super_admin"])
def test_staff_can_read_including_inactive(app, role):
    fake = FakeService()
    auth(app, fake, role)
    with TestClient(app) as client:
        response = client.get("/api/v1/admin/catalog/categories?is_active=false&page=2&page_size=5")
        detail = client.get("/api/v1/admin/catalog/categories/10")
    assert response.status_code == 200 and detail.status_code == 200
    assert response.json()["data"][0]["is_active"] is False
    assert response.json()["pagination"]["page"] == 2
    assert response.headers["cache-control"] == "private, no-store"
    assert "password_hash" not in response.text
    assert "secret" not in detail.text
    app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["inventory", "manager", "super_admin"])
def test_authorized_category_create_and_update(app, role):
    fake = FakeService()
    auth(app, fake, role)
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/admin/catalog/categories", json={"name": "Fresh", "slug": "fresh"}
        )
        updated = client.patch(
            "/api/v1/admin/catalog/categories/10", json={"name": "  Fresh   Food "}
        )
    assert created.status_code == 201 and updated.status_code == 200
    assert fake.calls[0][1]["payload"].is_active is False
    assert fake.calls[1][1]["payload"].name == "Fresh Food"
    assert updated.headers["cache-control"] == "private, no-store"
    app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["customer", "support"])
def test_mutations_forbidden_even_when_read_access_exists(app, role):
    fake = FakeService()
    auth(app, fake, role)
    with TestClient(app) as client:
        create = client.post(
            "/api/v1/admin/catalog/categories", json={"name": "Fresh", "slug": "fresh"}
        )
        update = client.patch("/api/v1/admin/catalog/categories/10", json={"name": "Changed"})
    assert create.status_code == update.status_code == 403
    assert fake.calls == []
    assert create.headers["cache-control"] == "private, no-store"
    app.dependency_overrides.clear()


def test_customer_cannot_read_admin_catalog(app):
    fake = FakeService()
    auth(app, fake, "customer")
    with TestClient(app) as client:
        response = client.get("/api/v1/admin/catalog/categories")
    assert response.status_code == 403 and fake.calls == []
    app.dependency_overrides.clear()


def test_missing_bearer_returns_401(app):
    app.dependency_overrides[get_session_service] = lambda: object()
    with TestClient(app) as client:
        response = client.get("/api/v1/admin/catalog/categories")
    assert response.status_code == 401
    assert response.headers["cache-control"] == "private, no-store"
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "path,method,payload",
    [
        ("/api/v1/admin/catalog/categories", "post", {"name": "Fresh", "slug": "BadSlug"}),
        ("/api/v1/admin/catalog/categories/10", "patch", {"slug": "changed"}),
        ("/api/v1/admin/catalog/categories/10", "patch", {"name": None}),
        ("/api/v1/admin/catalog/categories/10", "patch", {"is_active": None}),
        ("/api/v1/admin/catalog/categories/0", "patch", {"name": "Fresh"}),
        ("/api/v1/admin/catalog/categories/10", "patch", {"bad_field": "x"}),
    ],
)
def test_invalid_inputs_return_422_without_service_call(app, path, method, payload):
    fake = FakeService()
    auth(app, fake)
    with TestClient(app) as client:
        result = getattr(client, method)(path, json=payload)
    assert result.status_code == 422 and fake.calls == []
    assert result.headers["cache-control"] == "private, no-store"
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/admin/catalog/categories?page=0",
        "/api/v1/admin/catalog/categories?page_size=101",
        "/api/v1/admin/catalog/categories?sort_by=wrong",
        "/api/v1/admin/catalog/categories/0",
    ],
)
def test_invalid_read_parameters_return_422(app, path):
    fake = FakeService()
    auth(app, fake)
    with TestClient(app) as client:
        result = client.get(path)
    assert result.status_code == 422 and fake.calls == []
    app.dependency_overrides.clear()


def test_unknown_category_returns_safe_404(app):
    fake = FakeService()
    fake.not_found = True
    auth(app, fake)
    with TestClient(app) as client:
        response = client.get("/api/v1/admin/catalog/categories/99999")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    assert response.headers["cache-control"] == "private, no-store"
    app.dependency_overrides.clear()


def test_product_admin_and_media_routes_preserve_category_routes(app):
    with TestClient(app) as client:
        paths = client.get("/openapi.json").json()["paths"]
    assert "/api/v1/admin/catalog/products" in paths
    assert "/api/v1/admin/catalog/products/{product_id}/images" in paths
    assert "/api/v1/admin/catalog/categories" in paths
    assert "/api/v1/admin/catalog/categories/{category_id}" in paths
