"""Offline service tests for category ownership-independent staff administration."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import IntegrityError

from app.errors import AppError, BusinessConflictError, PermissionDeniedError, ResourceNotFoundError
from app.schemas.catalog_admin import CategoryCreateRequest, CategoryUpdateRequest
from app.services.catalog_admin import CategoryAdministrationService

NOW = datetime(2026, 11, 18, tzinfo=UTC)


def principal(role="manager", user_id=9):
    return SimpleNamespace(user=SimpleNamespace(id=user_id, role=role, is_active=True))


def category(id, slug, *, parent_id=None, is_active=False):
    return SimpleNamespace(
        id=id,
        slug=slug,
        name=slug.title(),
        parent_id=parent_id,
        description=None,
        image_url=None,
        sort_order=0,
        is_featured=False,
        is_active=is_active,
        created_at=NOW,
        updated_at=NOW,
    )


class FakeCategories:
    def __init__(self, items=None):
        self.items = {c.id: c for c in items or []}
        self.locked = 0

    def lock_hierarchy(self):
        self.locked += 1

    def get(self, category_id):
        return self.items.get(category_id)

    get_for_update = get

    def get_by_slug(self, slug):
        return next((c for c in self.items.values() if c.slug == slug), None)

    def get_children(self, parent_id):
        return [c for c in self.items.values() if c.parent_id == parent_id]

    def add(self, new):
        new.id = max(self.items, default=0) + 1
        new.created_at = new.updated_at = NOW
        self.items[new.id] = new
        return new

    def list_admin(self, *, offset, limit, search, is_active, parent_id, sort_by):
        data = list(self.items.values())
        if search:
            data = [c for c in data if search.lower() in c.name.lower() or search.lower() in c.slug]
        if is_active is not None:
            data = [c for c in data if c.is_active == is_active]
        if parent_id is not None:
            data = [c for c in data if c.parent_id == parent_id]
        data.sort(key=lambda c: (c.sort_order, c.name, c.id))
        return data[offset : offset + limit], len(data)


class FakeUow:
    def __init__(self, items=None, user_role="manager", active=True):
        self.categories = FakeCategories(items)
        user = SimpleNamespace(id=9, is_active=active, role=user_role)
        self.users = SimpleNamespace(
            get_active_by_id=lambda id: user if active and id == 9 else None,
            get_by_id_for_update=lambda id: user if id == 9 else None,
        )
        self.audits = []
        self.audit_logs = SimpleNamespace(add=lambda event: self.audits.append(event))
        self.commits = 0
        self.rollbacks = 0
        self.fail_commit = False

    def flush(self):
        pass

    def commit(self):
        if self.fail_commit:
            raise IntegrityError("INSERT", {}, Exception("unique conflict"))
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def setup(items=None, role="manager", active=True):
    uow = FakeUow(items=items, user_role=role, active=active)
    return CategoryAdministrationService(uow), uow


def test_create_draft_and_audit_one_transaction():
    service, uow = setup()
    created = service.create_category(
        principal=principal(),
        payload=CategoryCreateRequest(
            name="  Fresh   Produce ",
            slug="fresh-produce",
            image_url="/media/cat.png",
        ),
    )
    assert created.name == "Fresh Produce" and created.is_active is False
    assert uow.commits == 1 and uow.categories.locked == 1
    assert len(uow.audits) == 1
    assert uow.audits[0].action == "catalog.category.created"
    assert uow.audits[0].after_data["is_active"] is False


@pytest.mark.parametrize("role", ["customer", "support", "unknown"])
def test_service_rejects_unauthorized_writes(role):
    service, uow = setup(role=role)
    with pytest.raises(PermissionDeniedError):
        service.create_category(
            principal=principal(role),
            payload=CategoryCreateRequest(
                name="Fresh",
                slug="fresh",
            ),
        )
    assert uow.commits == 0 and uow.audits == []


@pytest.mark.parametrize("role", ["inventory", "manager", "super_admin"])
def test_allowed_staff_can_write(role):
    service, uow = setup(role=role)
    service.create_category(
        principal=principal(role),
        payload=CategoryCreateRequest(
            name="Fresh",
            slug="fresh",
        ),
    )
    assert uow.commits == 1


@pytest.mark.parametrize("role", ["support", "inventory", "manager", "super_admin"])
def test_allowed_staff_can_read_inactive_category(role):
    target = category(1, "draft")
    service, _ = setup([target], role=role)
    assert service.get_category(principal=principal(role), category_id=1) is target
    assert service.list_categories(principal=principal(role)).total == 1


def test_inactive_user_refused_even_if_token_role_authorized():
    service, _ = setup(active=False)
    with pytest.raises(PermissionDeniedError):
        service.get_category(principal=principal(), category_id=1)


def test_create_duplicate_slug_raises_conflict_without_commit():
    service, uow = setup([category(1, "fruit")])
    with pytest.raises(BusinessConflictError):
        service.create_category(
            principal=principal(),
            payload=CategoryCreateRequest(
                name="Fruit Again",
                slug="fruit",
            ),
        )
    assert uow.commits == 0 and uow.rollbacks == 1


def test_create_with_nonexistent_parent_returns_not_found():
    service, uow = setup()
    with pytest.raises(ResourceNotFoundError):
        service.create_category(
            principal=principal(),
            payload=CategoryCreateRequest(
                name="Apple",
                slug="apple",
                parent_id=777,
            ),
        )
    assert uow.commits == 0


def test_creating_active_child_under_draft_parent_is_rejected():
    service, _ = setup([category(1, "draft")])
    with pytest.raises(BusinessConflictError, match="active ancestors"):
        service.create_category(
            principal=principal(),
            payload=CategoryCreateRequest(
                name="Apple",
                slug="apple",
                parent_id=1,
                is_active=True,
            ),
        )


def test_cannot_self_parent_or_create_indirect_cycle():
    first = category(1, "one", is_active=True)
    second = category(2, "two", parent_id=1, is_active=True)
    third = category(3, "three", parent_id=2)
    service, uow = setup([first, second, third])
    for parent in (1, 3):
        with pytest.raises(BusinessConflictError, match="cycle"):
            service.update_category(
                principal=principal(),
                category_id=1,
                payload=CategoryUpdateRequest(parent_id=parent),
            )
    assert uow.commits == 0


def test_archive_rejected_with_active_descendants():
    first = category(1, "one", is_active=True)
    second = category(2, "two", parent_id=1, is_active=True)
    service, uow = setup([first, second])
    with pytest.raises(BusinessConflictError, match="active descendants"):
        service.update_category(
            principal=principal(), category_id=1, payload=CategoryUpdateRequest(is_active=False)
        )
    assert first.is_active is True and uow.commits == 0


def test_archive_allows_only_inactive_descendants_and_preserves_associations():
    parent = category(1, "one", is_active=True)
    child = category(2, "two", parent_id=1, is_active=False)
    service, uow = setup([parent, child])
    updated = service.update_category(
        principal=principal(), category_id=1, payload=CategoryUpdateRequest(is_active=False)
    )
    assert updated.is_active is False and child.parent_id == 1
    assert uow.commits == 1 and uow.audits[0].before_data["is_active"] is True
    assert uow.audits[0].after_data["is_active"] is False


def test_patch_name_only_and_clear_parent_with_null():
    item = category(1, "one", parent_id=2)
    parent = category(2, "two")
    service, uow = setup([item, parent])
    service.update_category(
        principal=principal(), category_id=1, payload=CategoryUpdateRequest(name="Updated")
    )
    assert item.name == "Updated" and item.parent_id == 2
    service.update_category(
        principal=principal(), category_id=1, payload=CategoryUpdateRequest(parent_id=None)
    )
    assert item.parent_id is None and uow.commits == 2


def test_reparent_active_category_under_inactive_parent_rejected():
    item = category(1, "active", is_active=True)
    inactive = category(2, "inactive")
    service, _ = setup([item, inactive])
    with pytest.raises(BusinessConflictError):
        service.update_category(
            principal=principal(), category_id=1, payload=CategoryUpdateRequest(parent_id=2)
        )


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://example.com/p.png",
        "https://cdn.example/p.png",
        "//evil/c",
        "/media/../x",
        "/media/%2E%2E/x",
        "/media/a?q=secret",
        "/media\\x",
        "javascript:alert(1)",
    ],
)
def test_untrusted_media_urls_rejected(bad_url):
    service, uow = setup()
    with pytest.raises(AppError) as exc:
        service.create_category(
            principal=principal(),
            payload=CategoryCreateRequest(
                name="One",
                slug="one",
                image_url=bad_url,
            ),
        )
    assert exc.value.status_code == 422 and uow.commits == 0


def test_noop_update_does_not_emit_audit_or_commit():
    item = category(1, "one")
    service, uow = setup([item])
    service.update_category(
        principal=principal(), category_id=1, payload=CategoryUpdateRequest(name=item.name)
    )
    assert uow.commits == 0 and uow.rollbacks == 1 and uow.audits == []


def test_empty_patch_is_rejected():
    service, _ = setup([category(1, "one")])
    with pytest.raises(AppError) as exc:
        service.update_category(
            principal=principal(), category_id=1, payload=CategoryUpdateRequest()
        )
    assert exc.value.status_code == 422


def test_integrity_conflict_rolls_back_and_returns_safe_message():
    service, uow = setup()
    uow.fail_commit = True
    with pytest.raises(BusinessConflictError) as exc:
        service.create_category(
            principal=principal(),
            payload=CategoryCreateRequest(
                name="One",
                slug="one",
            ),
        )
    assert "INSERT" not in str(exc.value) and uow.rollbacks >= 1


def test_unknown_category_update_404():
    service, uow = setup()
    with pytest.raises(ResourceNotFoundError):
        service.update_category(
            principal=principal(), category_id=999, payload=CategoryUpdateRequest(name="New")
        )
    assert uow.commits == 0


def test_active_category_cycle_takes_precedence_over_inactive_ancestor():
    service, uow = setup([category(1, "draft", parent_id=2), category(2, "parent", parent_id=1)])
    with pytest.raises(BusinessConflictError, match="must not contain cycles"):
        service.create_category(
            principal=principal(),
            payload=CategoryCreateRequest(
                name="New",
                slug="new",
                parent_id=1,
                is_active=True,
            ),
        )
    assert uow.commits == 0 and uow.rollbacks == 1
