"""HTTP contracts and permission boundaries for Phase 8 Part 3 product APIs."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.dependencies import (
    get_current_principal,
    get_product_administration_service,
    get_session_service,
)
from app.errors import ResourceNotFoundError

NOW = datetime(2026, 11, 18, tzinfo=UTC)


def item(id=10, *, is_active=False):
    return SimpleNamespace(
        id=id,
        category_id=None,
        name="Rice",
        slug=f"rice-{id}",
        brand=None,
        description=None,
        ingredients=None,
        allergen_information=None,
        storage_instructions=None,
        is_perishable=False,
        requires_expiry_tracking=False,
        is_featured=False,
        is_active=is_active,
        created_at=NOW,
        updated_at=NOW,
        category=None,
        variants=[
            SimpleNamespace(
                id=20,
                product_id=id,
                sku="SKU-20",
                barcode=None,
                variant_name="500 g",
                unit_code="g",
                package_content_quantity=None,
                package_content_unit_code=None,
                price=Decimal("65.00"),
                compare_at_price=None,
                reorder_level=Decimal("0"),
                allow_fractional_quantity=False,
                is_default=True,
                is_active=True,
                created_at=NOW,
                updated_at=NOW,
            )
        ],
        images=[],
    )


class FakeService:
    def __init__(self):
        self.calls = []
        self.missing = False

    def list_products(self, **kwargs):
        self.calls.append(("list", kwargs))
        return SimpleNamespace(
            items=[item()], page=kwargs["page"], page_size=kwargs["page_size"], total=1
        )

    def get_product(self, **kwargs):
        self.calls.append(("get", kwargs))
        if self.missing:
            raise ResourceNotFoundError("Product")
        return item(kwargs["product_id"])

    def create_product(self, **kwargs):
        self.calls.append(("create", kwargs))
        return item()

    def update_product(self, **kwargs):
        self.calls.append(("update", kwargs))
        return item(kwargs["product_id"])

    def update_availability(self, **kwargs):
        self.calls.append(("availability", kwargs))
        return item(kwargs["product_id"], is_active=kwargs["payload"].is_active)


def auth(app, fake, role="manager"):
    app.dependency_overrides[get_current_principal] = lambda: SimpleNamespace(
        user=SimpleNamespace(id=9, role=role)
    )
    app.dependency_overrides[get_product_administration_service] = lambda: fake


@pytest.mark.parametrize("role", ["support", "inventory", "manager", "super_admin"])
def test_staff_can_read_admin_drafts_and_variants(app, role):
    fake = FakeService()
    auth(app, fake, role)
    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/v1/admin/catalog/products?page=2&page_size=5&is_active=false&is_featured=true&q=rice"
            )
            detail = client.get("/api/v1/admin/catalog/products/10")
        assert response.status_code == detail.status_code == 200
        assert response.json()["pagination"]["page"] == 2
        assert fake.calls[0][1]["is_featured"] is True
        assert response.json()["data"][0]["is_active"] is False
        assert detail.json()["data"]["variants"][0]["sku"] == "SKU-20"
        assert response.headers["cache-control"] == "private, no-store"
        assert "password_hash" not in detail.text
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["manager", "super_admin"])
def test_manager_can_create_and_edit_product_without_publishing(app, role):
    fake = FakeService()
    auth(app, fake, role)
    try:
        with TestClient(app) as client:
            created = client.post(
                "/api/v1/admin/catalog/products", json={"name": "Rice", "slug": "rice"}
            )
            updated = client.patch(
                "/api/v1/admin/catalog/products/10", json={"brand": "Good brand"}
            )
        assert created.status_code == 201 and updated.status_code == 200
        assert fake.calls[0][1]["payload"].name == "Rice"
        assert fake.calls[1][1]["payload"].model_dump(exclude_unset=True) == {"brand": "Good brand"}
        assert created.headers["cache-control"] == "private, no-store"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["customer", "support", "inventory"])
def test_metadata_writes_are_forbidden_by_role(app, role):
    fake = FakeService()
    auth(app, fake, role)
    try:
        with TestClient(app) as client:
            create = client.post(
                "/api/v1/admin/catalog/products", json={"name": "Rice", "slug": "rice"}
            )
            patch = client.patch("/api/v1/admin/catalog/products/10", json={"name": "Other"})
        assert create.status_code == patch.status_code == 403
        assert fake.calls == []
        assert patch.headers["cache-control"] == "private, no-store"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["inventory", "manager", "super_admin"])
def test_availability_toggles_have_separate_permission(app, role):
    fake = FakeService()
    auth(app, fake, role)
    try:
        with TestClient(app) as client:
            response = client.patch(
                "/api/v1/admin/catalog/products/10/availability", json={"is_active": True}
            )
        assert response.status_code == 200 and response.json()["data"]["is_active"] is True
        assert fake.calls[0][0] == "availability"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["support", "customer"])
def test_availability_denied_to_non_inventory_roles(app, role):
    fake = FakeService()
    auth(app, fake, role)
    try:
        with TestClient(app) as client:
            response = client.patch(
                "/api/v1/admin/catalog/products/10/availability", json={"is_active": True}
            )
        assert response.status_code == 403 and fake.calls == []
    finally:
        app.dependency_overrides.clear()


def test_customer_cannot_read_internal_catalog(app):
    fake = FakeService()
    auth(app, fake, "customer")
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/admin/catalog/products")
        assert response.status_code == 403 and fake.calls == []
    finally:
        app.dependency_overrides.clear()


def test_missing_bearer_gets_private_401(app):
    app.dependency_overrides[get_session_service] = lambda: object()
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/admin/catalog/products")
        assert response.status_code == 401
        assert response.headers["cache-control"] == "private, no-store"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "path,method,payload",
    [
        ("/api/v1/admin/catalog/products", "post", {"name": "Rice", "slug": "INVALID"}),
        (
            "/api/v1/admin/catalog/products",
            "post",
            {"name": "Rice", "slug": "rice", "is_active": True},
        ),
        ("/api/v1/admin/catalog/products/10", "patch", {"slug": "cannot-edit"}),
        ("/api/v1/admin/catalog/products/10", "patch", {"is_active": True}),
        ("/api/v1/admin/catalog/products/10", "patch", {"name": None}),
        ("/api/v1/admin/catalog/products/10", "patch", {"bad_field": 4}),
        ("/api/v1/admin/catalog/products/10/availability", "patch", {"is_active": None}),
        ("/api/v1/admin/catalog/products/10/availability", "patch", {"other": "field"}),
        ("/api/v1/admin/catalog/products/0", "patch", {"name": "Rice"}),
    ],
)
def test_invalid_payloads_do_not_hit_service(app, path, method, payload):
    fake = FakeService()
    auth(app, fake)
    try:
        with TestClient(app) as client:
            response = getattr(client, method)(path, json=payload)
        assert response.status_code == 422 and fake.calls == []
        assert response.headers["cache-control"] == "private, no-store"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/admin/catalog/products?page=0",
        "/api/v1/admin/catalog/products?page_size=101",
        "/api/v1/admin/catalog/products?sort_by=random",
        "/api/v1/admin/catalog/products?category_id=0",
        "/api/v1/admin/catalog/products/0",
    ],
)
def test_invalid_query_rejected(app, path):
    fake = FakeService()
    auth(app, fake)
    try:
        with TestClient(app) as client:
            response = client.get(path)
        assert response.status_code == 422 and fake.calls == []
    finally:
        app.dependency_overrides.clear()


def test_not_found_is_safe_and_private(app):
    fake = FakeService()
    fake.missing = True
    auth(app, fake)
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/admin/catalog/products/987")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
        assert response.headers["cache-control"] == "private, no-store"
    finally:
        app.dependency_overrides.clear()


def test_product_routes_include_variant_and_media_management(app):
    with TestClient(app) as client:
        paths = client.get("/openapi.json").json()["paths"]
    assert set(paths["/api/v1/admin/catalog/products"]) == {"get", "post"}
    assert set(paths["/api/v1/admin/catalog/products/{product_id}"]) == {"get", "patch"}
    assert set(paths["/api/v1/admin/catalog/products/{product_id}/availability"]) == {"patch"}
    assert set(paths["/api/v1/admin/catalog/products/{product_id}/variants"]) == {"get", "post"}
    assert set(paths["/api/v1/admin/catalog/products/{product_id}/variants/{variant_id}"]) == {
        "get",
        "patch",
    }
    assert set(paths["/api/v1/admin/catalog/products/{product_id}/images"]) == {"get", "post"}
