"""Product image service transaction, ownership, primary and audit tests."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.errors import AppError, BusinessConflictError, PermissionDeniedError, ResourceNotFoundError
from app.models.catalog import ProductImage
from app.schemas.catalog_admin import ProductImageMetadataUpdateRequest
from app.services.catalog_admin_media import ProductImageAdministrationService
from app.services.media_storage import LocalMediaStore, ValidatedImage

NOW = datetime(2026, 11, 18, tzinfo=UTC)


def principal(role="manager"):
    return SimpleNamespace(user=SimpleNamespace(id=90, role=role, is_active=True))


def item(image_id, *, product_id=7, order=0, primary=False, key=None):
    return ProductImage(
        id=image_id,
        product_id=product_id,
        sort_order=order,
        alt_text="a",
        is_primary=primary,
        created_at=NOW,
        storage_key=key or "legacy-key",
    )


class FakeImageRepo:
    def __init__(self, images=None):
        self.images = list(images or [])
        self.next_id = 99

    def list_for_product(self, product_id):
        return sorted(
            [v for v in self.images if v.product_id == product_id],
            key=lambda v: (v.sort_order, v.id),
        )

    def get_for_product(self, product_id, image_id):
        return next(
            (v for v in self.images if v.id == image_id and v.product_id == product_id), None
        )

    def get_public_image(self, image_id):
        return next((v for v in self.images if v.id == image_id and v.product_id == 7), None)

    def add(self, record):
        record.id = self.next_id
        self.next_id += 1
        self.images.append(record)

    def delete(self, record):
        self.images.remove(record)

    def count_key_references(self, key):
        return sum(v.storage_key == key for v in self.images)


class FakeUow:
    def __init__(self, images=None, role="manager"):
        self.product = SimpleNamespace(id=7, updated_at=NOW)
        self.products = SimpleNamespace(
            locks=0, lock_catalog_writes=self.lock, get_admin_detail=self.get_product
        )
        self.product_images = FakeImageRepo(images)
        self.users = SimpleNamespace(get_active_by_id=self.user, get_by_id_for_update=self.user)
        self.role = role
        self.audit = []
        self.audit_logs = SimpleNamespace(add=self.audit.append)
        self.commits = 0
        self.rollbacks = 0
        self.flushes = []
        self.fail_commit = False

    def lock(self):
        self.products.locks += 1

    def get_product(self, product_id, for_update=False):
        return self.product if product_id == 7 else None

    def user(self, actor_id):
        return SimpleNamespace(id=actor_id, role=self.role, is_active=True)

    def flush(self):
        self.flushes.append([(v.id, v.is_primary) for v in self.product_images.images])

    def commit(self):
        if self.fail_commit:
            raise RuntimeError("database unavailable")
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def setup(tmp_path, images=None, role="manager"):
    uow = FakeUow(images, role=role)
    store = LocalMediaStore(tmp_path)
    return ProductImageAdministrationService(uow, store), uow, store


IMAGE = ValidatedImage(b"safely-encoded", "png", "image/png")


def test_first_image_is_primary_and_secure_object(tmp_path):
    service, uow, store = setup(tmp_path)
    created = service.create_image(
        principal=principal(), product_id=7, image=IMAGE, alt_text="Pasta", is_primary=False
    )
    assert created.is_primary and created.id == 99
    assert (store.root / created.storage_key).read_bytes() == IMAGE.content
    assert uow.commits == 1 and uow.rollbacks == 0 and uow.products.locks == 1
    assert uow.audit[0].action == "catalog.product_image.created"
    assert "storage_key" not in str(uow.audit[0].after_data) and "Pasta" not in str(
        uow.audit[0].after_data
    )


def test_adding_nonprimary_image_preserves_current_primary(tmp_path):
    old = item(12, primary=True)
    service, uow, _ = setup(tmp_path, [old])
    fresh = service.create_image(principal=principal(), product_id=7, image=IMAGE, is_primary=False)
    assert old.is_primary and not fresh.is_primary and uow.commits == 1


def test_primary_switch_demotes_before_promoting_new_image(tmp_path):
    old = item(12, primary=True)
    service, uow, _ = setup(tmp_path, [old])
    fresh = service.create_image(principal=principal(), product_id=7, image=IMAGE, is_primary=True)
    assert fresh.is_primary and not old.is_primary
    assert any((12, False) in batch for batch in uow.flushes)


def test_update_primary_switch_preserves_single_primary(tmp_path):
    first, second = item(12, primary=True), item(13, order=1)
    service, uow, _ = setup(tmp_path, [first, second])
    service.update_image(
        principal=principal(),
        product_id=7,
        image_id=13,
        payload=ProductImageMetadataUpdateRequest(is_primary=True, sort_order=-1),
    )
    assert not first.is_primary and second.is_primary and second.sort_order == -1
    assert uow.commits == 1


def test_explicit_primary_demotion_promotes_next_sorted_image(tmp_path):
    first, second = item(12, primary=True), item(13, order=10)
    service, uow, _ = setup(tmp_path, [first, second])
    service.update_image(
        principal=principal(),
        product_id=7,
        image_id=12,
        payload=ProductImageMetadataUpdateRequest(is_primary=False),
    )
    assert not first.is_primary and second.is_primary and uow.commits == 1


def test_only_primary_cannot_be_demoted(tmp_path):
    service, uow, _ = setup(tmp_path, [item(12, primary=True)])
    with pytest.raises(BusinessConflictError):
        service.update_image(
            principal=principal(),
            product_id=7,
            image_id=12,
            payload=ProductImageMetadataUpdateRequest(is_primary=False),
        )
    assert uow.commits == 0 and uow.rollbacks == 1


def test_empty_metadata_rejected_before_locks(tmp_path):
    service, uow, _ = setup(tmp_path, [item(12)])
    with pytest.raises(AppError):
        service.update_image(
            principal=principal(),
            product_id=7,
            image_id=12,
            payload=ProductImageMetadataUpdateRequest(),
        )
    assert uow.products.locks == 0


def test_delete_primary_promotes_next_and_commits(tmp_path):
    first, second = item(12, primary=True), item(13, order=5)
    service, uow, _ = setup(tmp_path, [first, second])
    service.delete_image(principal=principal(), product_id=7, image_id=12)
    assert second.is_primary and first not in uow.product_images.images
    assert uow.commits == 1 and uow.audit[0].action == "catalog.product_image.deleted"


def test_delete_only_image_removes_physical_storage_after_commit(tmp_path):
    service, uow, store = setup(tmp_path)
    key = store.save(IMAGE)
    uow.product_images.images.append(item(12, primary=True, key=key))
    service.delete_image(principal=principal(), product_id=7, image_id=12)
    assert not (store.root / key).exists() and not uow.product_images.images


def test_shared_legacy_storage_key_not_deleted(tmp_path):
    service, uow, store = setup(tmp_path)
    key = store.save(IMAGE)
    uow.product_images.images.extend([item(12, key=key), item(13, product_id=8, key=key)])
    service.delete_image(principal=principal(), product_id=7, image_id=12)
    assert (store.root / key).exists()


def test_failed_commit_cleans_up_new_file(tmp_path):
    service, uow, store = setup(tmp_path)
    uow.fail_commit = True
    with pytest.raises(RuntimeError):
        service.create_image(principal=principal(), product_id=7, image=IMAGE)
    assert uow.rollbacks == 1 and list(store.list_managed_files()) == []


@pytest.mark.parametrize("role", ["customer", "support", "inventory"])
def test_roles_cannot_modify_images(tmp_path, role):
    service, uow, store = setup(tmp_path, role=role)
    with pytest.raises(PermissionDeniedError):
        service.create_image(principal=principal(role), product_id=7, image=IMAGE)
    assert uow.commits == 0 and list(store.list_managed_files()) == []


@pytest.mark.parametrize("operation", ["update", "delete", "get"])
def test_cross_product_image_access_returns_not_found(tmp_path, operation):
    service, uow, _ = setup(tmp_path, [item(12, product_id=8)])
    with pytest.raises(ResourceNotFoundError):
        if operation == "get":
            service.get_image(principal=principal(), product_id=7, image_id=12)
        elif operation == "delete":
            service.delete_image(principal=principal(), product_id=7, image_id=12)
        else:
            service.update_image(
                principal=principal(),
                product_id=7,
                image_id=12,
                payload=ProductImageMetadataUpdateRequest(alt_text="updated"),
            )
    assert uow.commits == 0


def test_admin_read_missing_legacy_blob_returns_404(tmp_path):
    service, _, _ = setup(tmp_path, [item(12, key="old-storage-key")])
    with pytest.raises(ResourceNotFoundError):
        service.read_admin_content(principal=principal(), product_id=7, image_id=12)


def test_public_content_reads_managed_key_only(tmp_path):
    service, uow, store = setup(tmp_path)
    key = store.save(IMAGE)
    uow.product_images.images.append(item(12, key=key))
    assert service.read_public_content(image_id=12) == (IMAGE.content, "image/png")
    with pytest.raises(ResourceNotFoundError):
        service.read_public_content(image_id=99)


def test_delete_ignores_absent_storage_and_marks_db_complete(tmp_path):
    service, uow, _ = setup(tmp_path, [item(12, primary=True)])
    service.delete_image(principal=principal(), product_id=7, image_id=12)
    assert uow.commits == 1


def test_service_read_roles_allow_support_and_inventory(tmp_path):
    for role in ["support", "inventory", "manager", "super_admin"]:
        service, _, _ = setup(tmp_path, [item(12)], role=role)
        assert service.list_images(principal=principal(role), product_id=7)[0].id == 12
