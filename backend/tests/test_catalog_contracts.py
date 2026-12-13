"""Phase 8 Part 1: validate design-stage contracts and preserve public API baseline."""

from __future__ import annotations

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.schemas.catalog_admin import (
    CategoryCreateRequest,
    CategoryUpdateRequest,
    ProductAvailabilityUpdateRequest,
    ProductCreateRequest,
    ProductImageMetadataUpdateRequest,
    ProductUpdateRequest,
    VariantCreateRequest,
    VariantUpdateRequest,
)
from app.security.permissions import Permission, role_has_permission


def test_category_product_variant_and_image_admin_endpoints_registered(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert paths["/api/v1/admin/catalog/categories"].keys() == {"get", "post"}
    assert paths["/api/v1/admin/catalog/categories/{category_id}"].keys() == {"get", "patch"}
    assert set(paths["/api/v1/admin/catalog/products"]) == {"get", "post"}
    assert set(paths["/api/v1/admin/catalog/products/{product_id}"]) == {"get", "patch"}
    assert set(paths["/api/v1/admin/catalog/products/{product_id}/availability"]) == {"patch"}
    assert set(paths["/api/v1/admin/catalog/products/{product_id}/variants"]) == {"get", "post"}
    assert set(paths["/api/v1/admin/catalog/products/{product_id}/variants/{variant_id}"]) == {
        "get",
        "patch",
    }
    # Phase 8 Part 5 now registers the planned image endpoints.
    assert set(paths["/api/v1/admin/catalog/products/{product_id}/images"]) == {"get", "post"}
    assert set(paths["/api/v1/admin/catalog/products/{product_id}/images/{image_id}"]) == {
        "patch",
        "delete",
    }


def test_public_catalog_routes_remain_get_only(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    for path in (
        "/api/v1/categories",
        "/api/v1/categories/{slug}",
        "/api/v1/products",
        "/api/v1/products/{slug}",
    ):
        assert set(paths[path]) == {"get"}


def test_current_catalog_read_permissions_are_role_scoped() -> None:
    assert not role_has_permission("customer", Permission.CATALOG_PRODUCTS_MANAGE)
    assert not role_has_permission("support", Permission.CATALOG_PRODUCTS_MANAGE)
    assert not role_has_permission("inventory", Permission.CATALOG_PRODUCTS_MANAGE)
    for role in ("manager", "super_admin"):
        assert role_has_permission(role, Permission.CATALOG_PRODUCTS_MANAGE)
    for role in ("inventory", "manager", "super_admin"):
        assert role_has_permission(role, Permission.CATALOG_CATEGORIES_MANAGE)
        assert role_has_permission(role, Permission.CATALOG_VARIANTS_MANAGE)
    assert role_has_permission("support", Permission.CATALOG_PRODUCTS_READ)
    assert not role_has_permission("unknown", Permission.CATALOG_PRODUCTS_READ)


def test_category_create_accepts_valid_draft_and_normalizes_name() -> None:
    value = CategoryCreateRequest(name="  Fruit    & Vegetables ", slug="fruit-and-vegetables")
    assert value.name == "Fruit & Vegetables"
    assert value.is_active is False


@pytest.mark.parametrize("slug", ["Has-Upper", "two--hyphens", " bad", "end-", "a/b", ""])
def test_category_create_rejects_bad_slugs(slug: str) -> None:
    with pytest.raises(ValidationError):
        CategoryCreateRequest(name="Fruit", slug=slug)


def test_category_contract_forbids_unknown_fields_and_immutable_slug_patch() -> None:
    with pytest.raises(ValidationError):
        CategoryCreateRequest(name="Fruit", slug="fruit", unknown=True)
    with pytest.raises(ValidationError):
        CategoryUpdateRequest(slug="new-fruit")


def test_category_patch_distinguishes_omitted_null_and_update() -> None:
    req = CategoryUpdateRequest(parent_id=None, name="  New   Name ")
    assert req.model_fields_set == {"parent_id", "name"}
    assert req.name == "New Name"
    assert req.model_dump(exclude_unset=True) == {"name": "New Name", "parent_id": None}


def test_product_create_is_draft_and_requires_immutable_slug() -> None:
    req = ProductCreateRequest(name="Tomato", slug="tomato", category_id=None)
    assert "is_active" not in ProductCreateRequest.model_fields
    assert req.model_dump()["category_id"] is None
    with pytest.raises(ValidationError):
        ProductCreateRequest(name="Tomato", slug="tomato", is_active=True)
    with pytest.raises(ValidationError):
        ProductUpdateRequest(slug="changed")


def test_product_status_requires_explicit_boolean() -> None:
    assert ProductAvailabilityUpdateRequest(is_active=True).is_active is True
    with pytest.raises(ValidationError):
        ProductAvailabilityUpdateRequest()
    with pytest.raises(ValidationError):
        ProductAvailabilityUpdateRequest(is_active=True, is_featured=True)


def _variant_data(**overrides: object) -> dict[str, object]:
    data: dict[str, object] = {
        "sku": " SKU-01 ",
        "variant_name": " 500 g ",
        "unit_code": "pack",
        "package_content_quantity": "500.000",
        "package_content_unit_code": "g",
        "price": "64.50",
        "compare_at_price": "70.00",
    }
    data.update(overrides)
    return data


def test_variant_create_contract_defaults_and_normalization() -> None:
    req = VariantCreateRequest(**_variant_data())
    assert req.sku == "SKU-01"
    assert req.price == Decimal("64.50")
    assert req.is_active is False


@pytest.mark.parametrize(
    "change",
    [
        {"unit_code": "pack", "package_content_quantity": None},
        {"unit_code": "piece", "package_content_unit_code": None},
        {"price": "-1"},
        {"price": "1.999"},
        {"compare_at_price": "60.00"},
        {"sku": "  "},
        {"unit_code": "unknown"},
    ],
)
def test_variant_rejects_invalid_invariants(change: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        VariantCreateRequest(**_variant_data(**change))


def test_variant_update_accepts_partial_rows_without_improper_checks() -> None:
    patch = VariantUpdateRequest(compare_at_price=None, is_default=True)
    assert patch.model_fields_set == {"compare_at_price", "is_default"}
    assert patch.model_dump(exclude_unset=True)["compare_at_price"] is None


def test_image_metadata_is_strict_and_bounded() -> None:
    assert ProductImageMetadataUpdateRequest(alt_text=None).alt_text is None
    with pytest.raises(ValidationError):
        ProductImageMetadataUpdateRequest(storage_key="/etc/passwd")
    with pytest.raises(ValidationError):
        ProductImageMetadataUpdateRequest(alt_text="a" * 256)


@pytest.mark.parametrize(
    "cls,payload",
    [
        (CategoryUpdateRequest, {"is_active": None}),
        (CategoryUpdateRequest, {"name": None}),
        (ProductUpdateRequest, {"name": None}),
        (ProductUpdateRequest, {"is_featured": None}),
        (VariantUpdateRequest, {"price": None}),
        (VariantUpdateRequest, {"sku": None}),
        (ProductImageMetadataUpdateRequest, {"is_primary": None}),
    ],
)
def test_patch_rejects_null_for_non_nullable_columns(cls, payload):
    with pytest.raises(ValidationError):
        cls(**payload)
