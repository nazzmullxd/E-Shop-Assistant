"""Offline service checks for Product Management Part 8.3."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import IntegrityError

from app.errors import AppError, BusinessConflictError, PermissionDeniedError, ResourceNotFoundError
from app.models.catalog import Product, ProductVariant
from app.schemas.catalog_admin import (
    ProductAvailabilityUpdateRequest,
    ProductCreateRequest,
    ProductUpdateRequest,
)
from app.services.catalog_admin import ProductAdministrationService

NOW = datetime(2026, 11, 18, tzinfo=UTC)


def principal(role="manager"):
    return SimpleNamespace(user=SimpleNamespace(id=9, role=role, is_active=True))


def category(category_id=2, *, parent_id=None, is_active=True):
    return SimpleNamespace(id=category_id, parent_id=parent_id, is_active=is_active)


def product(product_id=10, *, is_active=False, category_id=None, variants=None):
    item = Product(
        id=product_id,
        name="Grocery",
        slug=f"grocery-{product_id}",
        category_id=category_id,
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
    )
    item.variants = [
        ProductVariant(
            sku=f"SKU-{i}",
            variant_name="Package",
            unit_code="piece",
            price=1,
            is_active=v[0],
            is_default=v[1],
            reorder_level=0,
        )
        for i, v in enumerate(variants or [])
    ]
    item.images = []
    return item


class FakeProducts:
    def __init__(self, items=()):
        self.items = {item.id: item for item in items}
        self.locks = 0
        self.row_locks = 0

    def lock_catalog_writes(self):
        self.locks += 1

    def get_admin_detail(self, id, *, for_update=False):
        self.row_locks += int(for_update)
        return self.items.get(id)

    def get_by_slug(self, slug):
        return next((x for x in self.items.values() if x.slug == slug), None)

    def add(self, p):
        p.id = max(self.items, default=0) + 1
        p.created_at = p.updated_at = NOW
        self.items[p.id] = p
        return p

    def list_admin(self, *, offset, limit, search, category_id, is_active, is_featured, sort_by):
        items = list(self.items.values())
        if search:
            items = [
                p for p in items if search.lower() in p.name.lower() or search.lower() in p.slug
            ]
        if category_id is not None:
            items = [p for p in items if p.category_id == category_id]
        if is_active is not None:
            items = [p for p in items if p.is_active == is_active]
        if is_featured is not None:
            items = [p for p in items if p.is_featured == is_featured]
        items.sort(key=lambda p: p.id, reverse=sort_by == "newest")
        return items[offset : offset + limit], len(items)


class FakeUow:
    def __init__(self, items=(), categories=(), role="manager", active=True):
        self.products = FakeProducts(items)
        self.category_data = {c.id: c for c in categories}
        self.categories = SimpleNamespace(get=lambda id: self.category_data.get(id))
        user = SimpleNamespace(id=9, role=role, is_active=active)
        self.users = SimpleNamespace(
            get_by_id_for_update=lambda id: user if id == 9 else None,
            get_active_by_id=lambda id: user if active and id == 9 else None,
        )
        self.audit = []
        self.audit_logs = SimpleNamespace(add=lambda event: self.audit.append(event))
        self.commits = self.rollbacks = self.flushes = 0
        self.conflict = False

    def flush(self):
        self.flushes += 1

    def commit(self):
        if self.conflict:
            raise IntegrityError("INSERT", {}, Exception("unique conflict"))
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def setup(items=(), categories=(), role="manager", active=True):
    uow = FakeUow(items, categories, role, active)
    return ProductAdministrationService(uow), uow


def create_payload(**kwargs):
    return ProductCreateRequest(name="  Brown   Rice  ", slug="brown-rice", **kwargs)


def publish_payload(value=True):
    return ProductAvailabilityUpdateRequest(is_active=value)


def test_create_draft_persists_and_audits_once():
    service, uow = setup(categories=[category()])
    item = service.create_product(
        principal=principal(), payload=create_payload(category_id=2), ip_address="127.0.0.1"
    )
    assert item.name == "Brown Rice" and item.is_active is False
    assert item.category_id == 2 and item.slug == "brown-rice"
    assert uow.commits == 1 and uow.flushes == 1 and uow.products.locks == 1
    assert uow.audit[0].action == "catalog.product.created" and uow.audit[0].actor_user_id == 9
    assert uow.audit[0].after_data["is_active"] is False


@pytest.mark.parametrize("role", ["manager", "super_admin"])
def test_product_create_permissions(role):
    service, uow = setup(role=role)
    service.create_product(principal=principal(role), payload=create_payload())
    assert uow.commits == 1


@pytest.mark.parametrize("role", ["customer", "support", "inventory", "unknown"])
def test_unauthorized_product_create_denied(role):
    service, uow = setup(role=role)
    with pytest.raises(PermissionDeniedError):
        service.create_product(principal=principal(role), payload=create_payload())
    assert uow.commits == 0 and uow.audit == []


@pytest.mark.parametrize("role", ["support", "inventory", "manager", "super_admin"])
def test_staff_can_read_drafts(role):
    draft = product()
    service, uow = setup([draft], role=role)
    assert service.get_product(principal=principal(role), product_id=10) is draft
    assert service.list_products(principal=principal(role), is_active=False).total == 1


@pytest.mark.parametrize("role", ["customer", "unknown"])
def test_customers_cannot_read_admin_products(role):
    service, _ = setup([product()], role=role)
    with pytest.raises(PermissionDeniedError):
        service.get_product(principal=principal(role), product_id=10)


def test_service_uses_authoritative_user_role_and_status():
    service, _ = setup([product()], role="inventory", active=True)
    with pytest.raises(PermissionDeniedError):
        service.update_product(
            principal=principal("manager"), product_id=10, payload=ProductUpdateRequest(name="New")
        )
    service, _ = setup([product()], active=False)
    with pytest.raises(PermissionDeniedError):
        service.get_product(principal=principal(), product_id=10)


def test_duplicate_slug_conflict_and_missing_category_404():
    service, uow = setup([product()])
    with pytest.raises(BusinessConflictError):
        service.create_product(
            principal=principal(), payload=ProductCreateRequest(name="x", slug="grocery-10")
        )
    with pytest.raises(ResourceNotFoundError):
        service.create_product(principal=principal(), payload=create_payload(category_id=999))
    assert uow.commits == 0 and uow.rollbacks == 2


def test_metadata_patch_is_truly_partial_and_does_not_publish():
    draft = product()
    service, uow = setup([draft])
    update = ProductUpdateRequest(
        brand="  Brand  ", description="Long editable product description"
    )
    result = service.update_product(principal=principal(), product_id=10, payload=update)
    assert result is draft and draft.name == "Grocery" and draft.brand == "  Brand  "
    assert draft.is_active is False and uow.commits == 1 and uow.products.row_locks == 1
    audit = uow.audit[0]
    assert audit.action == "catalog.product.updated"
    assert audit.before_data["changed_fields"] == ["brand", "description"]
    assert "Long editable product description" not in str(audit.before_data)
    assert "Long editable product description" not in str(audit.after_data)


def test_clearing_nullable_field_explicitly_and_noop_does_not_audit():
    draft = product()
    draft.brand = "Brand"
    service, uow = setup([draft])
    service.update_product(
        principal=principal(), product_id=10, payload=ProductUpdateRequest(brand=None)
    )
    assert draft.brand is None and uow.commits == 1
    service.update_product(
        principal=principal(), product_id=10, payload=ProductUpdateRequest(brand=None)
    )
    assert uow.commits == 1 and uow.rollbacks == 1 and len(uow.audit) == 1


def test_empty_patch_and_missing_product():
    service, uow = setup()
    with pytest.raises(AppError) as exc:
        service.update_product(principal=principal(), product_id=8, payload=ProductUpdateRequest())
    assert exc.value.status_code == 422
    with pytest.raises(ResourceNotFoundError):
        service.update_product(
            principal=principal(), product_id=8, payload=ProductUpdateRequest(name="New")
        )
    assert uow.commits == 0 and uow.rollbacks == 1


def test_active_product_cannot_move_to_inactive_category_or_ancestor():
    current = product(is_active=True, variants=[(True, True)])
    service, uow = setup([current], [category(2, is_active=False)])
    with pytest.raises(BusinessConflictError, match="active category"):
        service.update_product(
            principal=principal(), product_id=10, payload=ProductUpdateRequest(category_id=2)
        )
    service, uow = setup([current], [category(2, parent_id=3), category(3, is_active=False)])
    with pytest.raises(BusinessConflictError, match="active category"):
        service.update_product(
            principal=principal(), product_id=10, payload=ProductUpdateRequest(category_id=2)
        )


def test_draft_may_link_inactive_category_but_must_not_publish():
    draft = product(category_id=2, variants=[(True, True)])
    service, uow = setup([draft], [category(2, is_active=False)])
    with pytest.raises(BusinessConflictError):
        service.update_availability(principal=principal(), product_id=10, payload=publish_payload())
    assert not draft.is_active and uow.commits == 0


@pytest.mark.parametrize(
    "variants",
    [
        [],
        [(False, True)],
        [(True, False)],
        [(True, False), (True, False)],
        [(True, True), (True, True)],
    ],
)
def test_publish_requires_one_active_default_variant(variants):
    draft = product(variants=variants)
    service, uow = setup([draft])
    with pytest.raises(BusinessConflictError, match="active default variant"):
        service.update_availability(principal=principal(), product_id=10, payload=publish_payload())
    assert uow.commits == 0 and draft.is_active is False


def test_publish_success_then_archive_writes_two_audit_events():
    draft = product(variants=[(True, True), (True, False), (False, False)], category_id=2)
    service, uow = setup([draft], [category(2)])
    service.update_availability(principal=principal(), product_id=10, payload=publish_payload())
    assert draft.is_active and uow.commits == 1
    service.update_availability(
        principal=principal(), product_id=10, payload=publish_payload(False)
    )
    assert not draft.is_active and uow.commits == 2 and uow.products.locks == 2
    assert [event.action for event in uow.audit] == [
        "catalog.product.published",
        "catalog.product.archived",
    ]


@pytest.mark.parametrize("role", ["inventory", "manager", "super_admin"])
def test_inventory_and_management_can_toggle_availability(role):
    service, uow = setup([product(variants=[(True, True)])], role=role)
    service.update_availability(principal=principal(role), product_id=10, payload=publish_payload())
    assert uow.commits == 1


@pytest.mark.parametrize("role", ["support", "customer", "unknown"])
def test_support_and_customers_cannot_publish(role):
    service, uow = setup([product(variants=[(True, True)])], role=role)
    with pytest.raises(PermissionDeniedError):
        service.update_availability(
            principal=principal(role), product_id=10, payload=publish_payload()
        )
    assert uow.commits == 0


def test_idempotent_availability_does_not_write():
    service, uow = setup([product()])
    service.update_availability(
        principal=principal(), product_id=10, payload=publish_payload(False)
    )
    assert uow.commits == 0 and uow.audit == [] and uow.rollbacks == 1


def test_category_missing_or_corrupt_ancestry_rejected():
    target = product(category_id=2, variants=[(True, True)])
    service, _ = setup([target], [category(2, parent_id=3)])
    with pytest.raises(BusinessConflictError, match="hierarchy"):
        service.update_availability(principal=principal(), product_id=10, payload=publish_payload())
    service, _ = setup([target], [category(2, parent_id=3), category(3, parent_id=2)])
    with pytest.raises(BusinessConflictError, match="cycle"):
        service.update_availability(principal=principal(), product_id=10, payload=publish_payload())


def test_duplicate_database_constraint_rolls_back_with_safe_conflict():
    service, uow = setup()
    uow.conflict = True
    with pytest.raises(BusinessConflictError, match="conflicts"):
        service.create_product(principal=principal(), payload=create_payload())
    assert uow.rollbacks >= 1 and uow.commits == 0


def test_update_conflict_rolls_back():
    item = product()
    service, uow = setup([item])
    uow.conflict = True
    with pytest.raises(BusinessConflictError):
        service.update_product(
            principal=principal(), product_id=10, payload=ProductUpdateRequest(name="Renamed")
        )
    assert uow.rollbacks >= 1 and uow.commits == 0


def test_admin_listing_featured_filter_and_draft_visibility():
    a, b = product(10), product(11)
    a.is_featured = True
    service, _ = setup([a, b])
    result = service.list_products(principal=principal(), is_featured=True, is_active=False)
    assert [p.id for p in result.items] == [10] and result.total == 1
