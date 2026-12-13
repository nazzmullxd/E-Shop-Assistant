"""Offline service acceptance: variant writes, invariants, permissions and audit."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import IntegrityError

from app.errors import AppError, BusinessConflictError, PermissionDeniedError, ResourceNotFoundError
from app.models.catalog import ProductVariant
from app.schemas.catalog_admin import VariantCreateRequest, VariantUpdateRequest
from app.services.catalog_admin_media import VariantAdministrationService

NOW = datetime(2026, 11, 18, tzinfo=UTC)


def principal(role="manager"):
    return SimpleNamespace(user=SimpleNamespace(id=90, role=role, is_active=True))


def variant(
    vid=12,
    *,
    product_id=7,
    sku=None,
    price="30.00",
    is_active=True,
    is_default=False,
    barcode=None,
    unit_code="piece",
    allow_fractional_quantity=False,
):
    return ProductVariant(
        id=vid,
        product_id=product_id,
        sku=sku or f"SKU-{vid}",
        barcode=barcode,
        variant_name=f"Variant {vid}",
        unit_code=unit_code,
        package_content_quantity=None,
        package_content_unit_code=None,
        price=Decimal(price),
        compare_at_price=None,
        reorder_level=Decimal("0"),
        allow_fractional_quantity=allow_fractional_quantity,
        is_active=is_active,
        is_default=is_default,
        created_at=NOW,
        updated_at=NOW,
    )


def create(**overrides):
    data = {"sku": "NEW-1", "variant_name": "750 g", "unit_code": "g", "price": "41.00"}
    data.update(overrides)
    return VariantCreateRequest(**data)


class FakeVariantRepo:
    def __init__(self, variants):
        self.variants = variants
        self.next_id = 100

    def list_for_product(self, product_id):
        return [v for v in self.variants if v.product_id == product_id]

    def get_for_product(self, product_id, variant_id):
        return next(
            (v for v in self.variants if v.product_id == product_id and v.id == variant_id), None
        )

    def get_conflicting_sku(self, sku, *, exclude_id=None):
        return next(
            (
                v
                for v in self.variants
                if v.id != exclude_id and v.sku and v.sku.strip().lower() == sku.lower()
            ),
            None,
        )

    def get_conflicting_barcode(self, barcode, *, exclude_id=None):
        return next(
            (
                v
                for v in self.variants
                if v.id != exclude_id and v.barcode and v.barcode.strip() == barcode
            ),
            None,
        )

    def add(self, item):
        item.id = self.next_id
        self.next_id += 1
        self.variants.append(item)


class FakeProductRepo:
    def __init__(self, products):
        self.products = {p.id: p for p in products}
        self.locks = 0
        self.requested_locks = []

    def lock_catalog_writes(self):
        self.locks += 1

    def get_admin_detail(self, product_id, for_update=False):
        self.requested_locks.append(for_update)
        return self.products.get(product_id)


class FakeUow:
    def __init__(self, products, variants, *, role="manager"):
        self.products = FakeProductRepo(products)
        self.product_variants = FakeVariantRepo(variants)
        self.role = role
        self.users = SimpleNamespace(
            get_active_by_id=lambda user_id: SimpleNamespace(id=user_id, role=role, is_active=True),
            get_by_id_for_update=lambda user_id: SimpleNamespace(
                id=user_id, role=role, is_active=True
            ),
        )
        self.audit = []
        self.audit_logs = SimpleNamespace(add=self.audit.append)
        self.commits = 0
        self.rollbacks = 0
        self.flushes = []

    def flush(self):
        self.flushes.append([(v.id, v.is_default) for v in self.product_variants.variants])

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def setup(*, published=False, variants=None, role="manager"):
    product = SimpleNamespace(id=7, is_active=published, updated_at=NOW)
    uow = FakeUow([product], variants if variants is not None else [], role=role)
    return VariantAdministrationService(uow), uow


def test_create_draft_variant_preserves_inactive_defaults_and_audits_safely():
    service, uow = setup()
    created = service.create_variant(
        principal=principal(),
        product_id=7,
        payload=create(sku="  NEW-1  ", is_default=True, barcode=" 002 "),
    )
    assert created.sku == "NEW-1" and created.barcode == "002"
    assert created.is_default and not created.is_active
    assert uow.commits == 1 and uow.rollbacks == 0 and uow.products.locks == 1
    assert uow.products.requested_locks == [True]
    assert uow.audit[0].action == "catalog.variant.created"
    assert "sku" not in str(uow.audit[0].after_data) and "41.00" not in str(uow.audit[0].after_data)
    assert uow.products.products[7].updated_at > NOW


def test_published_product_can_add_an_inactive_nondefault_variant():
    default = variant(is_default=True)
    service, uow = setup(published=True, variants=[default])
    created = service.create_variant(principal=principal(), product_id=7, payload=create())
    assert not created.is_default and not created.is_active and default.is_default
    assert uow.commits == 1


def test_published_product_can_add_new_active_default_with_flush_first():
    old = variant(is_default=True)
    service, uow = setup(published=True, variants=[old])
    new = service.create_variant(
        principal=principal(), product_id=7, payload=create(is_default=True, is_active=True)
    )
    assert not old.is_default and new.is_default and new.is_active
    assert len(uow.flushes) >= 2
    assert uow.flushes[-1][0] == (old.id, False)
    assert uow.commits == 1


def test_update_changes_default_atomically_and_keeps_publication_valid():
    old = variant(12, is_default=True)
    selected = variant(13)
    service, uow = setup(published=True, variants=[old, selected])
    updated = service.update_variant(
        principal=principal(),
        product_id=7,
        variant_id=13,
        payload=VariantUpdateRequest(is_default=True, price="50.00"),
    )
    assert updated.is_default and not old.is_default
    assert updated.price == Decimal("50.00")
    assert uow.commits == 1 and uow.flushes[-1][0] == (old.id, False)
    assert uow.audit[0].after_data["changed_fields"] == ["is_default", "price"]
    assert "50" not in str(uow.audit[0].after_data)


@pytest.mark.parametrize(
    "patch",
    [
        {"is_default": False},
        {"is_active": False},
        {"is_default": False, "is_active": False},
    ],
)
def test_cannot_remove_active_default_from_published_product(patch):
    service, uow = setup(published=True, variants=[variant(is_default=True)])
    with pytest.raises(BusinessConflictError):
        service.update_variant(
            principal=principal(),
            product_id=7,
            variant_id=12,
            payload=VariantUpdateRequest(**patch),
        )
    assert uow.commits == 0 and uow.rollbacks == 1


def test_cannot_promote_inactive_default_to_published_product():
    old = variant(is_default=True)
    inactive = variant(13, is_active=False)
    service, uow = setup(published=True, variants=[old, inactive])
    with pytest.raises(BusinessConflictError):
        service.update_variant(
            principal=principal(),
            product_id=7,
            variant_id=13,
            payload=VariantUpdateRequest(is_default=True),
        )
    assert uow.commits == 0 and uow.rollbacks == 1


def test_published_product_with_broken_default_requires_repair():
    service, uow = setup(published=True, variants=[variant(is_default=False)])
    with pytest.raises(BusinessConflictError):
        service.create_variant(principal=principal(), product_id=7, payload=create())
    assert uow.commits == 0


def test_draft_can_remove_default_and_archive_variant():
    old = variant(is_default=True)
    service, uow = setup(variants=[old])
    service.update_variant(
        principal=principal(),
        product_id=7,
        variant_id=12,
        payload=VariantUpdateRequest(is_default=False, is_active=False),
    )
    assert not old.is_default and not old.is_active and uow.commits == 1


def test_no_op_update_does_not_write_or_audit():
    v = variant()
    service, uow = setup(variants=[v])
    result = service.update_variant(
        principal=principal(),
        product_id=7,
        variant_id=12,
        payload=VariantUpdateRequest(price="30.00"),
    )
    assert result is v and uow.commits == 0 and uow.audit == []


def test_reject_empty_update():
    service, uow = setup(variants=[variant()])
    with pytest.raises(AppError) as exc:
        service.update_variant(
            principal=principal(), product_id=7, variant_id=12, payload=VariantUpdateRequest()
        )
    assert exc.value.status_code == 422 and uow.products.locks == 0


@pytest.mark.parametrize(
    "patch",
    [
        {"price": "35.00"},
        {"barcode": " 222 "},
        {"reorder_level": "1.500"},
        {"variant_name": "Updated Name"},
        {"unit_code": "kg", "allow_fractional_quantity": True},
    ],
)
def test_valid_partial_updates(patch):
    service, uow = setup(variants=[variant()])
    result = service.update_variant(
        principal=principal(), product_id=7, variant_id=12, payload=VariantUpdateRequest(**patch)
    )
    assert uow.commits == 1 and result.updated_at > NOW


@pytest.mark.parametrize(
    "patch",
    [
        {"compare_at_price": "25.00"},
        {"unit_code": "pack"},
        {"package_content_quantity": "12.000"},
        {"allow_fractional_quantity": True},
        {"sku": None},
    ],
)
def test_merged_patch_validations(patch):
    service, uow = setup(variants=[variant()])
    if patch == {"sku": None}:
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            VariantUpdateRequest(**patch)
    else:
        with pytest.raises(AppError):
            service.update_variant(
                principal=principal(),
                product_id=7,
                variant_id=12,
                payload=VariantUpdateRequest(**patch),
            )
        assert uow.commits == 0


@pytest.mark.parametrize(
    "create_patch",
    [
        {"allow_fractional_quantity": True, "unit_code": "piece"},
        {
            "allow_fractional_quantity": True,
            "unit_code": "pack",
            "package_content_quantity": "1.000",
            "package_content_unit_code": "piece",
        },
    ],
)
def test_reject_fractional_non_bulk_units(create_patch):
    service, uow = setup()
    with pytest.raises(AppError):
        service.create_variant(principal=principal(), product_id=7, payload=create(**create_patch))
    assert uow.commits == 0 and uow.rollbacks == 1


@pytest.mark.parametrize("sku", ["sku-12", "  SKU-12  "])
def test_reject_duplicate_sku_across_products_case_insensitively(sku):
    service, uow = setup(variants=[variant(sku="SKU-12", product_id=30)])
    with pytest.raises(BusinessConflictError, match="SKU"):
        service.create_variant(principal=principal(), product_id=7, payload=create(sku=sku))
    assert uow.commits == 0 and uow.rollbacks == 1


def test_reject_duplicate_barcode_across_products_after_trim():
    service, uow = setup(variants=[variant(barcode=" 999 ", product_id=30)])
    with pytest.raises(BusinessConflictError, match="Barcode"):
        service.create_variant(principal=principal(), product_id=7, payload=create(barcode="999"))
    assert uow.commits == 0


def test_update_self_identifier_does_not_conflict():
    service, uow = setup(variants=[variant(sku="SKU-12", barcode="999")])
    service.update_variant(
        principal=principal(),
        product_id=7,
        variant_id=12,
        payload=VariantUpdateRequest(sku="sku-12", barcode="999"),
    )
    assert uow.commits == 1


def test_cross_product_variant_is_not_found():
    service, uow = setup(variants=[variant(product_id=55)])
    with pytest.raises(ResourceNotFoundError):
        service.update_variant(
            principal=principal(),
            product_id=7,
            variant_id=12,
            payload=VariantUpdateRequest(price="50.00"),
        )
    assert uow.commits == 0 and uow.rollbacks == 1
    with pytest.raises(ResourceNotFoundError):
        service.get_variant(principal=principal(), product_id=7, variant_id=12)


def test_missing_product_is_not_found():
    service, uow = setup()
    with pytest.raises(ResourceNotFoundError):
        service.create_variant(principal=principal(), product_id=99, payload=create())
    assert uow.commits == 0 and uow.rollbacks == 1


@pytest.mark.parametrize("role", ["inventory", "manager", "super_admin"])
def test_authorized_staff_can_write(role):
    service, uow = setup(role=role)
    service.create_variant(principal=principal(role), product_id=7, payload=create())
    assert uow.commits == 1


@pytest.mark.parametrize("role", ["customer", "support", "invalid"])
def test_unauthorized_role_cannot_write(role):
    service, uow = setup(role=role)
    with pytest.raises(PermissionDeniedError):
        service.create_variant(principal=principal(role), product_id=7, payload=create())
    assert uow.commits == 0 and uow.rollbacks == 1


@pytest.mark.parametrize("role", ["inventory", "manager", "super_admin", "support"])
def test_staff_can_read_drafts(role):
    service, uow = setup(role=role, variants=[variant(is_active=False)])
    assert len(service.list_variants(principal=principal(role), product_id=7)) == 1
    assert (
        service.get_variant(principal=principal(role), product_id=7, variant_id=12).is_active
        is False
    )


def test_customer_cannot_read_admin_variants():
    service, uow = setup(role="customer", variants=[variant()])
    with pytest.raises(PermissionDeniedError):
        service.list_variants(principal=principal("customer"), product_id=7)


def test_integrity_error_rolls_back_and_is_translated():
    service, uow = setup()

    def fail():
        raise IntegrityError("INSERT", {}, RuntimeError("unique violation"))

    uow.commit = fail
    with pytest.raises(BusinessConflictError):
        service.create_variant(principal=principal(), product_id=7, payload=create())
    assert uow.rollbacks == 1
