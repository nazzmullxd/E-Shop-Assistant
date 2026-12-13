"""Variant HTTP behavior and role checks, without a real database connection."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.dependencies import (
    get_current_principal,
    get_session_service,
    get_variant_administration_service,
)
from app.errors import ResourceNotFoundError

NOW = datetime(2026, 11, 18, tzinfo=UTC)
ROOT = "/api/v1/admin/catalog/products/7/variants"


def example(vid=12, *, product_id=7):
    return SimpleNamespace(
        id=vid,
        product_id=product_id,
        sku=f"SKU-{vid}",
        barcode=None,
        variant_name="Rice 500 g",
        unit_code="pack",
        package_content_quantity=Decimal("500.000"),
        package_content_unit_code="g",
        price=Decimal("55.00"),
        compare_at_price=None,
        reorder_level=Decimal("0"),
        allow_fractional_quantity=False,
        is_default=False,
        is_active=False,
        created_at=NOW,
        updated_at=NOW,
    )


class Stub:
    def __init__(self):
        self.calls = []
        self.not_found = False

    def list_variants(self, **kwargs):
        self.calls.append(("list", kwargs))
        return [example()]

    def get_variant(self, **kwargs):
        self.calls.append(("get", kwargs))
        if self.not_found:
            raise ResourceNotFoundError("Product variant")
        return example(kwargs["variant_id"])

    def create_variant(self, **kwargs):
        self.calls.append(("create", kwargs))
        return example()

    def update_variant(self, **kwargs):
        self.calls.append(("update", kwargs))
        return example(kwargs["variant_id"])


def auth(app, stub, role="manager"):
    app.dependency_overrides[get_current_principal] = lambda: SimpleNamespace(
        user=SimpleNamespace(id=90, role=role)
    )
    app.dependency_overrides[get_variant_administration_service] = lambda: stub


@pytest.mark.parametrize("role", ["support", "inventory", "manager", "super_admin"])
def test_staff_can_list_and_get_variants(app, role):
    stub = Stub()
    auth(app, stub, role)
    try:
        with TestClient(app) as client:
            listing = client.get(ROOT)
            detail = client.get(ROOT + "/12")
        assert listing.status_code == detail.status_code == 200
        assert listing.json()["data"][0]["is_active"] is False
        assert detail.json()["data"]["price"] == "55.00"
        assert detail.headers["Cache-Control"] == "private, no-store"
        assert stub.calls[0][1]["product_id"] == 7
        assert stub.calls[1][1]["variant_id"] == 12
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["inventory", "manager", "super_admin"])
def test_staff_can_create_and_patch_variants(app, role):
    stub = Stub()
    auth(app, stub, role)
    try:
        with TestClient(app) as client:
            created = client.post(
                ROOT,
                json={
                    "sku": " ABC ",
                    "variant_name": "Rice",
                    "unit_code": "kg",
                    "price": "24.00",
                    "is_active": True,
                    "is_default": True,
                },
            )
            updated = client.patch(ROOT + "/12", json={"price": "30.25", "barcode": None})
        assert created.status_code == 201 and updated.status_code == 200
        assert stub.calls[0][1]["payload"].sku == "ABC"
        assert stub.calls[0][1]["payload"].is_default is True
        assert stub.calls[1][1]["payload"].model_dump(exclude_unset=True) == {
            "price": Decimal("30.25"),
            "barcode": None,
        }
        assert created.headers["Cache-Control"] == "private, no-store"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["customer", "support", "unknown"])
def test_reject_unauthorized_variant_writes_at_http_boundary(app, role):
    stub = Stub()
    auth(app, stub, role)
    try:
        with TestClient(app) as client:
            create = client.post(
                ROOT,
                json={
                    "sku": "AAA",
                    "variant_name": "Rice",
                    "unit_code": "piece",
                    "price": "10.00",
                },
            )
            patch = client.patch(ROOT + "/12", json={"is_default": True})
        assert create.status_code == patch.status_code == 403
        assert stub.calls == []
    finally:
        app.dependency_overrides.clear()


def test_customers_cannot_access_variant_admin_reads(app):
    stub = Stub()
    auth(app, stub, "customer")
    try:
        with TestClient(app) as client:
            listing = client.get(ROOT)
            detail = client.get(ROOT + "/12")
        assert listing.status_code == detail.status_code == 403
        assert stub.calls == []
    finally:
        app.dependency_overrides.clear()


def test_bearer_required_and_private(app):
    app.dependency_overrides[get_session_service] = lambda: object()
    try:
        with TestClient(app) as client:
            r = client.get(ROOT)
        assert r.status_code == 401
        assert r.headers["Cache-Control"] == "private, no-store"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "path,method,payload",
    [
        (ROOT, "post", {"variant_name": "Name", "unit_code": "piece", "price": "1.00"}),
        (ROOT, "post", {"sku": " ", "variant_name": "Name", "unit_code": "piece", "price": "1.00"}),
        (
            ROOT,
            "post",
            {"sku": "TEST", "variant_name": "Name", "unit_code": "fake", "price": "1.00"},
        ),
        (
            ROOT,
            "post",
            {"sku": "TEST", "variant_name": "Name", "unit_code": "pack", "price": "1.00"},
        ),
        (ROOT, "post", {"sku": "TEST", "variant_name": "Name", "unit_code": "g", "price": "1.001"}),
        (ROOT, "post", {"sku": "TEST", "variant_name": "Name", "unit_code": "g", "price": "-1"}),
        (
            ROOT,
            "post",
            {
                "sku": "TEST",
                "variant_name": "Name",
                "unit_code": "g",
                "price": "1",
                "stock_quantity": 40,
            },
        ),
        (
            ROOT,
            "post",
            {
                "sku": "TEST",
                "variant_name": "Name",
                "unit_code": "g",
                "price": "10",
                "compare_at_price": "9",
            },
        ),
        (
            ROOT,
            "post",
            {
                "sku": "TEST",
                "variant_name": "Name",
                "unit_code": "g",
                "price": "1",
                "product_id": 99,
            },
        ),
        (ROOT + "/12", "patch", {"price": None}),
        (ROOT + "/12", "patch", {"unit_code": None}),
        (ROOT + "/12", "patch", {"sku": None}),
        (ROOT + "/12", "patch", {"inventory_quantity": "300"}),
        (ROOT + "/12", "patch", {"product_id": 55}),
        (ROOT + "/12", "patch", {"price": "-2"}),
        (ROOT + "/12", "patch", {"reorder_level": "0.1234"}),
        (ROOT + "/12", "patch", {"is_default": None}),
        (ROOT + "/12", "patch", {"variant_name": "  "}),
        (
            "/api/v1/admin/catalog/products/0/variants",
            "post",
            {"sku": "X", "variant_name": "X", "unit_code": "piece", "price": "1"},
        ),
        (ROOT + "/0", "patch", {"price": "5"}),
    ],
)
def test_invalid_payload_and_identifiers_do_not_call_service(app, path, method, payload):
    stub = Stub()
    auth(app, stub)
    try:
        with TestClient(app) as client:
            response = getattr(client, method)(path, json=payload)
        assert response.status_code == 422 and stub.calls == []
        assert response.headers["Cache-Control"] == "private, no-store"
    finally:
        app.dependency_overrides.clear()


def test_not_found_does_not_expose_other_product_variant(app):
    stub = Stub()
    stub.not_found = True
    auth(app, stub)
    try:
        with TestClient(app) as client:
            response = client.get(ROOT + "/99")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
        assert response.headers["Cache-Control"] == "private, no-store"
    finally:
        app.dependency_overrides.clear()


def test_openapi_variant_routes_and_public_catalog_unmodified(app):
    with TestClient(app) as client:
        paths = client.get("/openapi.json").json()["paths"]
    assert set(paths[ROOT.replace("7", "{product_id}")]) == {"get", "post"}
    assert set(paths[ROOT.replace("7", "{product_id}") + "/{variant_id}"]) == {"get", "patch"}
    for path in (
        "/api/v1/categories",
        "/api/v1/categories/{slug}",
        "/api/v1/products",
        "/api/v1/products/{slug}",
    ):
        assert set(paths[path]) == {"get"}
