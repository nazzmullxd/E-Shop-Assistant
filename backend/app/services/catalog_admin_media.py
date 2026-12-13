"""Variant prices and images, with product locks and compensating media cleanup."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.errors import AppError, BusinessConflictError, ResourceNotFoundError
from app.errors import transaction_write as catalog_write
from app.models.audit import AuditLog
from app.models.catalog import Product, ProductImage, ProductVariant
from app.schemas.catalog_admin import (
    ProductImageMetadataUpdateRequest,
    VariantCreateRequest,
    VariantUpdateRequest,
)
from app.security.permissions import Permission
from app.services.authorization import authorized_actor
from app.services.catalog_admin import require_product
from app.services.media_storage import LocalMediaStore, ValidatedImage
from app.services.sessions import AuthenticatedPrincipal

_FRACTIONAL_UNITS = frozenset({"g", "kg", "ml", "l"})


def authorize_media(
    uow: SqlAlchemyUnitOfWork,
    principal: AuthenticatedPrincipal,
    write_permission: Permission,
    *,
    write: bool = False,
) -> int:
    permission = write_permission if write else Permission.CATALOG_PRODUCTS_READ
    authorized_actor(uow, principal, permission, lock=write)
    return principal.user.id


class VariantAdministrationService:
    def __init__(self, uow: SqlAlchemyUnitOfWork) -> None:
        self.uow = uow

    def _variant(self, product_id: int, variant_id: int) -> ProductVariant:
        variant = self.uow.product_variants.get_for_product(product_id, variant_id)
        if variant is None:
            raise ResourceNotFoundError("Product variant")
        return variant

    @staticmethod
    def _validate_fields(data: dict[str, object]) -> None:
        quantity = data["package_content_quantity"]
        content_unit = data["package_content_unit_code"]
        if (quantity is None) != (content_unit is None):
            raise AppError(
                code="INVALID_VARIANT",
                status_code=422,
                message="Package quantity and unit must be supplied together.",
            )
        if data["unit_code"] == "pack" and quantity is None:
            raise AppError(
                code="INVALID_VARIANT",
                status_code=422,
                message="Pack variants require package content details.",
            )
        if data["compare_at_price"] is not None and data["compare_at_price"] < data["price"]:
            raise AppError(
                code="INVALID_VARIANT",
                status_code=422,
                message="Compare-at price cannot be lower than price.",
            )
        if data["allow_fractional_quantity"] and data["unit_code"] not in _FRACTIONAL_UNITS:
            raise AppError(
                code="INVALID_VARIANT",
                status_code=422,
                message="Fractional quantities are allowed only for weight or volume units.",
            )

    def _check_identifiers(self, data: dict[str, object], *, exclude_id: int | None = None) -> None:
        sku = data["sku"]
        if sku is None or not str(sku).strip():
            raise AppError(code="INVALID_VARIANT", status_code=422, message="SKU is required.")
        if (
            self.uow.product_variants.get_conflicting_sku(str(sku), exclude_id=exclude_id)
            is not None
        ):
            raise BusinessConflictError("SKU is already in use.")
        barcode = data["barcode"]
        if (
            barcode is not None
            and self.uow.product_variants.get_conflicting_barcode(
                str(barcode),
                exclude_id=exclude_id,
            )
            is not None
        ):
            raise BusinessConflictError("Barcode is already in use.")

    @staticmethod
    def _check_published_default(product: Product, variants: list[ProductVariant]) -> None:
        if product.is_active and sum(bool(v.is_default and v.is_active) for v in variants) != 1:
            raise BusinessConflictError(
                "Published products require exactly one active default variant."
            )

    @staticmethod
    def _safe_details(variant: ProductVariant) -> dict[str, object]:
        # No prices, barcodes, SKU, or free-form user content in audit metadata.
        return {
            "product_id": variant.product_id,
            "variant_id": variant.id,
            "is_active": variant.is_active,
            "is_default": variant.is_default,
        }

    def _make_default(self, product_id: int, selected: ProductVariant) -> None:
        # A partial unique index enforces one default. Flush the demotion *before*
        # a promotion; a combined flush could attempt the promotion first.
        existing = self.uow.product_variants.list_for_product(product_id)
        previous = [item for item in existing if item.is_default and item.id != selected.id]
        if previous:
            now = datetime.now(UTC)
            for item in previous:
                item.is_default = False
                item.updated_at = now
            self.uow.flush()
        selected.is_default = True

    def list_variants(
        self, *, principal: AuthenticatedPrincipal, product_id: int
    ) -> list[ProductVariant]:
        authorize_media(self.uow, principal, Permission.CATALOG_VARIANTS_MANAGE)
        require_product(self.uow, product_id)
        return self.uow.product_variants.list_for_product(product_id)

    def get_variant(
        self, *, principal: AuthenticatedPrincipal, product_id: int, variant_id: int
    ) -> ProductVariant:
        authorize_media(self.uow, principal, Permission.CATALOG_VARIANTS_MANAGE)
        require_product(self.uow, product_id)
        return self._variant(product_id, variant_id)

    def create_variant(
        self,
        *,
        principal: AuthenticatedPrincipal,
        product_id: int,
        payload: VariantCreateRequest,
        ip_address: str | None = None,
    ) -> ProductVariant:
        with catalog_write(self.uow, "Variant conflicts with existing catalog data."):
            self.uow.products.lock_catalog_writes()
            actor_id = authorize_media(
                self.uow, principal, Permission.CATALOG_VARIANTS_MANAGE, write=True
            )
            product = require_product(self.uow, product_id, lock=True)
            data = payload.model_dump()
            self._validate_fields(data)
            self._check_identifiers(data)
            if product.is_active and data["is_default"] and not data["is_active"]:
                raise BusinessConflictError(
                    "The default variant of a published product must be active."
                )
            # New variants begin as drafts unless explicitly activated.
            variant = ProductVariant(product_id=product_id, **{**data, "is_default": False})
            self.uow.product_variants.add(variant)
            self.uow.flush()
            if data["is_default"]:
                self._make_default(product_id, variant)
            # Avoid relying on the possibly already-loaded product.variants collection.
            variants = self.uow.product_variants.list_for_product(product_id)
            self._check_published_default(product, variants)
            product.updated_at = datetime.now(UTC)
            self.uow.audit_logs.add(
                AuditLog(
                    actor_user_id=actor_id,
                    entity_type="product_variant",
                    entity_id=str(variant.id),
                    action="catalog.variant.created",
                    before_data=None,
                    after_data=self._safe_details(variant),
                    ip_address=ip_address,
                )
            )
            self.uow.commit()
            return variant

    def update_variant(
        self,
        *,
        principal: AuthenticatedPrincipal,
        product_id: int,
        variant_id: int,
        payload: VariantUpdateRequest,
        ip_address: str | None = None,
    ) -> ProductVariant:
        updates = payload.model_dump(exclude_unset=True)
        if not updates:
            raise AppError(
                code="EMPTY_VARIANT_UPDATE",
                status_code=422,
                message="Provide an editable variant field.",
            )
        with catalog_write(self.uow, "Variant conflicts with existing catalog data."):
            self.uow.products.lock_catalog_writes()
            actor_id = authorize_media(
                self.uow, principal, Permission.CATALOG_VARIANTS_MANAGE, write=True
            )
            product = require_product(self.uow, product_id, lock=True)
            variant = self._variant(product_id, variant_id)
            merged = {field: getattr(variant, field) for field in VariantCreateRequest.model_fields}
            merged.update(updates)
            self._validate_fields(merged)
            # Validation applies to all writes, including historical variants
            # with nullable SKU; new edits must bring them into compliance.
            self._check_identifiers(merged, exclude_id=variant.id)
            changed_fields = sorted(
                k for k, value in updates.items() if getattr(variant, k) != value
            )
            if not changed_fields:
                self.uow.rollback()
                return variant
            before = self._safe_details(variant)
            # Setting is_default=false is permitted for drafts only, unless an
            # alternative active default is promoted in a separate operation.
            promoting = updates.get("is_default") is True and not variant.is_default
            if promoting:
                for key, value in updates.items():
                    if key != "is_default":
                        setattr(variant, key, value)
                self._make_default(product_id, variant)
            else:
                for key, value in updates.items():
                    setattr(variant, key, value)
            self._check_published_default(
                product, self.uow.product_variants.list_for_product(product_id)
            )
            variant.updated_at = datetime.now(UTC)
            product.updated_at = variant.updated_at
            self.uow.audit_logs.add(
                AuditLog(
                    actor_user_id=actor_id,
                    entity_type="product_variant",
                    entity_id=str(variant.id),
                    action="catalog.variant.updated",
                    before_data={**before, "changed_fields": changed_fields},
                    after_data={**self._safe_details(variant), "changed_fields": changed_fields},
                    ip_address=ip_address,
                )
            )
            self.uow.commit()
            return variant


logger = logging.getLogger("app.services.catalog_admin_images")


class ProductImageAdministrationService:
    def __init__(self, uow: SqlAlchemyUnitOfWork, storage: LocalMediaStore) -> None:
        self.uow = uow
        self.storage = storage

    def _image(self, product_id: int, image_id: int) -> ProductImage:
        result = self.uow.product_images.get_for_product(product_id, image_id)
        if result is None:
            raise ResourceNotFoundError("Product image")
        return result

    @staticmethod
    def _details(image: ProductImage) -> dict[str, object]:
        # No opaque media keys, uploaded filenames, or free-text alt text in audit logs.
        return {
            "product_id": image.product_id,
            "image_id": image.id,
            "sort_order": image.sort_order,
            "is_primary": image.is_primary,
        }

    def _promote(self, images: list[ProductImage], selected: ProductImage) -> None:
        old = [image for image in images if image.is_primary and image.id != selected.id]
        if old:
            for image in old:
                image.is_primary = False
            # PostgreSQL partial unique index is immediate; flush old demotion first.
            self.uow.flush()
        selected.is_primary = True

    def list_images(
        self, *, principal: AuthenticatedPrincipal, product_id: int
    ) -> list[ProductImage]:
        authorize_media(self.uow, principal, Permission.CATALOG_PRODUCTS_MANAGE)
        require_product(self.uow, product_id)
        return self.uow.product_images.list_for_product(product_id)

    def get_image(
        self, *, principal: AuthenticatedPrincipal, product_id: int, image_id: int
    ) -> ProductImage:
        authorize_media(self.uow, principal, Permission.CATALOG_PRODUCTS_MANAGE)
        require_product(self.uow, product_id)
        return self._image(product_id, image_id)

    def create_image(
        self,
        *,
        principal: AuthenticatedPrincipal,
        product_id: int,
        image: ValidatedImage,
        alt_text: str | None = None,
        sort_order: int = 0,
        is_primary: bool = False,
        ip_address: str | None = None,
    ) -> ProductImage:
        stored_key = None
        committed = False
        try:
            self.uow.products.lock_catalog_writes()
            actor_id = authorize_media(
                self.uow, principal, Permission.CATALOG_PRODUCTS_MANAGE, write=True
            )
            product = require_product(self.uow, product_id, lock=True)
            existing = self.uow.product_images.list_for_product(product_id)
            stored_key = self.storage.save(image)
            record = ProductImage(
                product_id=product_id,
                storage_key=stored_key,
                alt_text=alt_text,
                sort_order=sort_order,
                is_primary=False,
            )
            self.uow.product_images.add(record)
            self.uow.flush()
            if is_primary or not existing or not any(item.is_primary for item in existing):
                self._promote(existing, record)
            product.updated_at = datetime.now(UTC)
            self.uow.audit_logs.add(
                AuditLog(
                    actor_user_id=actor_id,
                    entity_type="product_image",
                    entity_id=str(record.id),
                    action="catalog.product_image.created",
                    before_data=None,
                    after_data=self._details(record),
                    ip_address=ip_address,
                )
            )
            self.uow.commit()
            committed = True
            return record
        except IntegrityError:
            self.uow.rollback()
            raise BusinessConflictError("Image conflicts with existing catalog data.") from None
        except Exception:
            self.uow.rollback()
            raise
        finally:
            if stored_key is not None and not committed:
                try:
                    self.storage.delete(stored_key)
                except OSError:
                    logger.warning(
                        "Image upload compensation failed; schedule orphan reconciliation"
                    )

    def update_image(
        self,
        *,
        principal: AuthenticatedPrincipal,
        product_id: int,
        image_id: int,
        payload: ProductImageMetadataUpdateRequest,
        ip_address: str | None = None,
    ) -> ProductImage:
        updates = payload.model_dump(exclude_unset=True)
        if not updates:
            raise AppError(
                code="EMPTY_IMAGE_UPDATE",
                message="Provide image metadata to update.",
                status_code=422,
            )
        with catalog_write(self.uow, "Image conflicts with existing catalog data."):
            self.uow.products.lock_catalog_writes()
            actor_id = authorize_media(
                self.uow, principal, Permission.CATALOG_PRODUCTS_MANAGE, write=True
            )
            product = require_product(self.uow, product_id, lock=True)
            record = self._image(product_id, image_id)
            images = self.uow.product_images.list_for_product(product_id)
            before = self._details(record)
            changed = {
                key: value for key, value in updates.items() if getattr(record, key) != value
            }
            if not changed:
                self.uow.rollback()
                return record
            # A product with images always has a primary. Explicit demotion
            # promotes the next image in stable sort/id order (or retains self).
            if changed.get("is_primary") is True:
                self._promote(images, record)
            elif changed.get("is_primary") is False and record.is_primary:
                replacement = next((item for item in images if item.id != image_id), None)
                if replacement is None:
                    raise BusinessConflictError("The only image must remain primary.")
                record.is_primary = False
                self.uow.flush()
                replacement.is_primary = True
            for key, value in changed.items():
                if key != "is_primary":
                    setattr(record, key, value)
            product.updated_at = datetime.now(UTC)
            self.uow.audit_logs.add(
                AuditLog(
                    actor_user_id=actor_id,
                    entity_type="product_image",
                    entity_id=str(record.id),
                    action="catalog.product_image.updated",
                    before_data=before,
                    after_data={**self._details(record), "changed_fields": sorted(changed)},
                    ip_address=ip_address,
                )
            )
            self.uow.commit()
            return record

    def delete_image(
        self,
        *,
        principal: AuthenticatedPrincipal,
        product_id: int,
        image_id: int,
        ip_address: str | None = None,
    ) -> None:
        with catalog_write(self.uow, "Image removal conflicts with existing catalog data."):
            self.uow.products.lock_catalog_writes()
            actor_id = authorize_media(
                self.uow, principal, Permission.CATALOG_PRODUCTS_MANAGE, write=True
            )
            product = require_product(self.uow, product_id, lock=True)
            record = self._image(product_id, image_id)
            images = self.uow.product_images.list_for_product(product_id)
            was_primary = record.is_primary
            key = record.storage_key
            before = self._details(record)
            self.uow.product_images.delete(record)
            self.uow.flush()
            if was_primary:
                survivors = [item for item in images if item.id != image_id]
                if survivors:
                    survivors[0].is_primary = True
            product.updated_at = datetime.now(UTC)
            self.uow.audit_logs.add(
                AuditLog(
                    actor_user_id=actor_id,
                    entity_type="product_image",
                    entity_id=str(image_id),
                    action="catalog.product_image.deleted",
                    before_data=before,
                    after_data={"product_id": product_id, "image_id": image_id},
                    ip_address=ip_address,
                )
            )
            self.uow.commit()
        # Delete only after the association transaction commits, and only if
        # no remaining association references the same object key. A failed
        # unlink is a recoverable orphan for the reconciliation worker.
        try:
            if (
                self.storage.is_managed_key(key)
                and self.uow.product_images.count_key_references(key) == 0
            ):
                self.storage.delete(key)
        except (OSError, ValueError):
            logger.warning(
                "Committed image deletion requires orphan reconciliation (image_id=%s)", image_id
            )

    def read_admin_content(
        self, *, principal: AuthenticatedPrincipal, product_id: int, image_id: int
    ) -> tuple[bytes, str]:
        record = self.get_image(principal=principal, product_id=product_id, image_id=image_id)
        return self._read_key(record.storage_key)

    def read_public_content(self, *, image_id: int) -> tuple[bytes, str]:
        record = self.uow.product_images.get_public_image(image_id)
        if record is None:
            raise ResourceNotFoundError("Product image")
        return self._read_key(record.storage_key)

    def _read_key(self, key: str) -> tuple[bytes, str]:
        if not self.storage.is_managed_key(key):
            raise ResourceNotFoundError("Product image")
        try:
            return self.storage.read(key)
        except FileNotFoundError:
            raise ResourceNotFoundError("Product image") from None
