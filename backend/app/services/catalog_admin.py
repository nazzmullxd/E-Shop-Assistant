"""Category and product metadata administration; catalog writes retain the advisory lock."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import unquote, urlsplit

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.errors import (
    AppError,
    BusinessConflictError,
    ResourceNotFoundError,
)
from app.errors import transaction_write as catalog_write
from app.models.audit import AuditLog
from app.models.catalog import Category, Product
from app.schemas.catalog_admin import (
    CategoryCreateRequest,
    CategoryUpdateRequest,
    ProductAvailabilityUpdateRequest,
    ProductCreateRequest,
    ProductUpdateRequest,
)
from app.security.permissions import (
    Permission,
    ensure_role_has_any_permission,
    ensure_role_has_permissions,
)
from app.services.authorization import active_actor, authorized_actor
from app.services.sessions import AuthenticatedPrincipal


def require_product(uow: SqlAlchemyUnitOfWork, product_id: int, *, lock: bool = False) -> Product:
    product = uow.products.get_admin_detail(product_id, for_update=lock)
    if product is None:
        raise ResourceNotFoundError("Product")
    return product


@dataclass(frozen=True)
class CategoryAdminPage:
    items: list[Category]
    total: int
    page: int
    page_size: int


class CategoryAdministrationService:
    def __init__(self, uow: SqlAlchemyUnitOfWork) -> None:
        self.uow = uow

    def _authorize(self, principal: AuthenticatedPrincipal, *, write: bool = False) -> int:
        # Re-read authoritative account status and role at the service boundary.
        user = active_actor(self.uow, principal, lock=write)
        if write:
            ensure_role_has_permissions(user.role, Permission.CATALOG_CATEGORIES_MANAGE)
        else:
            ensure_role_has_any_permission(
                user.role,
                Permission.CATALOG_PRODUCTS_READ,
                Permission.CATALOG_CATEGORIES_MANAGE,
            )
        return principal.user.id

    @staticmethod
    def _snapshot(category: Category) -> dict[str, object]:
        return {
            "id": category.id,
            "parent_id": category.parent_id,
            "name": category.name,
            "slug": category.slug,
            "description": category.description,
            "image_url": category.image_url,
            "sort_order": category.sort_order,
            "is_featured": category.is_featured,
            "is_active": category.is_active,
        }

    @staticmethod
    def _validate_image_url(image_url: str | None) -> None:
        if image_url is None:
            return
        # Until approved CDN hosts are configured in Part 8.5, permit only
        # unambiguous first-party media paths; avoid open redirects and SSRF.
        parsed = urlsplit(image_url)
        decoded = unquote(image_url)
        if (
            not image_url.startswith("/media/")
            or image_url.startswith("//")
            or parsed.scheme
            or parsed.netloc
            or parsed.query
            or parsed.fragment
            or "\\" in decoded
            or "//" in decoded
            or "%" in image_url
            or any(ch.isspace() or ord(ch) < 32 for ch in decoded)
            or any(part in (".", "..") for part in decoded.split("/"))
            or not decoded.startswith("/media/")
            or decoded.endswith("/")
        ):
            raise AppError(
                code="INVALID_CATEGORY_IMAGE_URL",
                message="Use a first-party /media/ path for category images.",
                status_code=422,
            )

    def _get_category(self, category_id: int, *, lock: bool = False) -> Category:
        category = (
            self.uow.categories.get_for_update(category_id)
            if lock
            else self.uow.categories.get(category_id)
        )
        if category is None:
            raise ResourceNotFoundError("Category")
        return category

    def _ancestors(
        self, parent_id: int | None, *, child_id: int | None = None, require_active: bool = False
    ) -> None:
        seen: set[int] = set()
        while parent_id is not None:
            if parent_id in seen or parent_id == child_id:
                message = (
                    "Category hierarchy contains a cycle."
                    if require_active
                    else "Category hierarchy must not contain cycles."
                )
                raise BusinessConflictError(message)
            seen.add(parent_id)
            parent = self._get_category(parent_id)
            if require_active and not parent.is_active:
                raise BusinessConflictError("An active category requires active ancestors.")
            parent_id = parent.parent_id

    def _assert_no_active_descendants(self, category_id: int) -> None:
        pending = [category_id]
        visited = {category_id}
        while pending:
            parent = pending.pop()
            for child in self.uow.categories.get_children(parent):
                if child.id in visited:
                    raise BusinessConflictError("Category hierarchy contains a cycle.")
                visited.add(child.id)
                if child.is_active:
                    raise BusinessConflictError(
                        "Archive active descendants before archiving this category."
                    )
                pending.append(child.id)

    def list_categories(
        self,
        *,
        principal: AuthenticatedPrincipal,
        page: int = 1,
        page_size: int = 20,
        search: str | None = None,
        is_active: bool | None = None,
        parent_id: int | None = None,
        sort_by: str = "sort_order",
    ) -> CategoryAdminPage:
        self._authorize(principal)
        items, total = self.uow.categories.list_admin(
            offset=(page - 1) * page_size,
            limit=page_size,
            search=search,
            is_active=is_active,
            parent_id=parent_id,
            sort_by=sort_by,
        )
        return CategoryAdminPage(items, total, page, page_size)

    def get_category(self, *, principal: AuthenticatedPrincipal, category_id: int) -> Category:
        self._authorize(principal)
        return self._get_category(category_id)

    def create_category(
        self,
        *,
        principal: AuthenticatedPrincipal,
        payload: CategoryCreateRequest,
        ip_address: str | None = None,
    ) -> Category:
        with catalog_write(self.uow, "Category conflicts with existing data."):
            self.uow.categories.lock_hierarchy()
            actor_id = self._authorize(principal, write=True)
            self._validate_image_url(payload.image_url)
            if self.uow.categories.get_by_slug(payload.slug) is not None:
                raise BusinessConflictError("Category slug is already in use.")
            self._ancestors(payload.parent_id)
            if payload.is_active:
                self._ancestors(payload.parent_id, require_active=True)
            category = Category(**payload.model_dump())
            self.uow.categories.add(category)
            self.uow.flush()
            self.uow.audit_logs.add(
                AuditLog(
                    actor_user_id=actor_id,
                    entity_type="category",
                    entity_id=str(category.id),
                    action="catalog.category.created",
                    before_data=None,
                    after_data=self._snapshot(category),
                    ip_address=ip_address,
                )
            )
            self.uow.commit()
            return category

    def update_category(
        self,
        *,
        principal: AuthenticatedPrincipal,
        category_id: int,
        payload: CategoryUpdateRequest,
        ip_address: str | None = None,
    ) -> Category:
        updates = payload.model_dump(exclude_unset=True)
        if not updates:
            raise AppError(
                code="EMPTY_CATEGORY_UPDATE",
                message="Provide an editable category field.",
                status_code=422,
            )
        with catalog_write(self.uow, "Category conflicts with existing data."):
            self.uow.categories.lock_hierarchy()
            actor_id = self._authorize(principal, write=True)
            category = self._get_category(category_id, lock=True)
            before = self._snapshot(category)
            if "image_url" in updates:
                self._validate_image_url(updates["image_url"])
            new_parent_id = updates.get("parent_id", category.parent_id)
            if new_parent_id is not None:
                self._ancestors(new_parent_id, child_id=category.id)
            new_active = updates.get("is_active", category.is_active)
            if new_active:
                self._ancestors(new_parent_id, require_active=True)
            elif category.is_active:
                self._assert_no_active_descendants(category.id)
            for key, value in updates.items():
                setattr(category, key, value)
            after = self._snapshot(category)
            if after != before:
                category.updated_at = datetime.now(UTC)
                self.uow.audit_logs.add(
                    AuditLog(
                        actor_user_id=actor_id,
                        entity_type="category",
                        entity_id=str(category.id),
                        action="catalog.category.updated",
                        before_data=before,
                        after_data=after,
                        ip_address=ip_address,
                    )
                )
                self.uow.commit()
            else:
                self.uow.rollback()
            return category


@dataclass(frozen=True)
class ProductAdminPage:
    items: list[Product]
    total: int
    page: int
    page_size: int


class ProductAdministrationService:
    def __init__(self, uow: SqlAlchemyUnitOfWork) -> None:
        self.uow = uow

    def _authorize(
        self, principal: AuthenticatedPrincipal, permission: Permission, *, write: bool = False
    ) -> int:
        authorized_actor(self.uow, principal, permission, lock=write)
        return principal.user.id

    @staticmethod
    def _audit_details(product: Product) -> dict[str, object]:
        # Keep user-authored product content out of the audit log.
        return {
            "id": product.id,
            "category_id": product.category_id,
            "slug": product.slug,
            "is_active": product.is_active,
            "is_featured": product.is_featured,
        }

    def _validate_category(
        self, category_id: int | None, *, require_active: bool
    ) -> Category | None:
        if category_id is None:
            return None
        category = self.uow.categories.get(category_id)
        if category is None:
            raise ResourceNotFoundError("Category")
        if require_active:
            seen: set[int] = set()
            cursor: Category = category
            while True:
                if cursor.id in seen:
                    raise BusinessConflictError("Category ancestry contains a cycle.")
                seen.add(cursor.id)
                if not cursor.is_active:
                    raise BusinessConflictError(
                        "Published products require active category ancestry."
                    )
                if cursor.parent_id is None:
                    break
                parent = self.uow.categories.get(cursor.parent_id)
                if parent is None:
                    raise BusinessConflictError("Category hierarchy is invalid.")
                cursor = parent
        return category

    @staticmethod
    def _validate_publishable(product: Product) -> None:
        active_variants = [v for v in product.variants if v.is_active]
        active_defaults = [v for v in active_variants if v.is_default]
        if not active_variants or len(active_defaults) != 1:
            raise BusinessConflictError(
                "Publishing requires an active default variant and at least one active variant."
            )

    def list_products(
        self,
        *,
        principal: AuthenticatedPrincipal,
        page: int = 1,
        page_size: int = 20,
        search: str | None = None,
        category_id: int | None = None,
        is_active: bool | None = None,
        is_featured: bool | None = None,
        sort_by: str = "newest",
    ) -> ProductAdminPage:
        self._authorize(principal, Permission.CATALOG_PRODUCTS_READ)
        items, count = self.uow.products.list_admin(
            offset=(page - 1) * page_size,
            limit=page_size,
            search=search,
            category_id=category_id,
            is_active=is_active,
            is_featured=is_featured,
            sort_by=sort_by,
        )
        return ProductAdminPage(items, count, page, page_size)

    def get_product(self, *, principal: AuthenticatedPrincipal, product_id: int) -> Product:
        self._authorize(principal, Permission.CATALOG_PRODUCTS_READ)
        return require_product(self.uow, product_id)

    def create_product(
        self,
        *,
        principal: AuthenticatedPrincipal,
        payload: ProductCreateRequest,
        ip_address: str | None = None,
    ) -> Product:
        with catalog_write(self.uow, "Product conflicts with existing data."):
            self.uow.products.lock_catalog_writes()
            actor_id = self._authorize(principal, Permission.CATALOG_PRODUCTS_MANAGE, write=True)
            if self.uow.products.get_by_slug(payload.slug) is not None:
                raise BusinessConflictError("Product slug is already in use.")
            self._validate_category(payload.category_id, require_active=False)
            product = Product(**payload.model_dump(), is_active=False)
            self.uow.products.add(product)
            self.uow.flush()
            self.uow.audit_logs.add(
                AuditLog(
                    actor_user_id=actor_id,
                    entity_type="product",
                    entity_id=str(product.id),
                    action="catalog.product.created",
                    before_data=None,
                    after_data=self._audit_details(product),
                    ip_address=ip_address,
                )
            )
            self.uow.commit()
            return require_product(self.uow, product.id)

    def update_product(
        self,
        *,
        principal: AuthenticatedPrincipal,
        product_id: int,
        payload: ProductUpdateRequest,
        ip_address: str | None = None,
    ) -> Product:
        updates = payload.model_dump(exclude_unset=True)
        if not updates:
            raise AppError(
                code="EMPTY_PRODUCT_UPDATE",
                message="Provide an editable product field.",
                status_code=422,
            )
        with catalog_write(self.uow, "Product conflicts with existing data."):
            self.uow.products.lock_catalog_writes()
            actor_id = self._authorize(principal, Permission.CATALOG_PRODUCTS_MANAGE, write=True)
            product = require_product(self.uow, product_id, lock=True)
            if "category_id" in updates:
                self._validate_category(updates["category_id"], require_active=product.is_active)
            before_details = self._audit_details(product)
            # Compare the complete values, but never store user-provided prose in the audit trail.
            changed_fields = sorted(k for k, v in updates.items() if getattr(product, k) != v)
            if not changed_fields:
                self.uow.rollback()
                return product
            for key, value in updates.items():
                setattr(product, key, value)
            product.updated_at = datetime.now(UTC)
            self.uow.audit_logs.add(
                AuditLog(
                    actor_user_id=actor_id,
                    entity_type="product",
                    entity_id=str(product.id),
                    action="catalog.product.updated",
                    before_data={**before_details, "changed_fields": changed_fields},
                    after_data={**self._audit_details(product), "changed_fields": changed_fields},
                    ip_address=ip_address,
                )
            )
            self.uow.commit()
            return product

    def update_availability(
        self,
        *,
        principal: AuthenticatedPrincipal,
        product_id: int,
        payload: ProductAvailabilityUpdateRequest,
        ip_address: str | None = None,
    ) -> Product:
        with catalog_write(self.uow, "Product conflicts with existing data."):
            self.uow.products.lock_catalog_writes()
            actor_id = self._authorize(
                principal, Permission.CATALOG_PRODUCTS_AVAILABILITY_MANAGE, write=True
            )
            product = require_product(self.uow, product_id, lock=True)
            if product.is_active == payload.is_active:
                self.uow.rollback()
                return product
            if payload.is_active:
                self._validate_category(product.category_id, require_active=True)
                self._validate_publishable(product)
            before_details = self._audit_details(product)
            product.is_active = payload.is_active
            product.updated_at = datetime.now(UTC)
            self.uow.audit_logs.add(
                AuditLog(
                    actor_user_id=actor_id,
                    entity_type="product",
                    entity_id=str(product.id),
                    action="catalog.product.published"
                    if payload.is_active
                    else "catalog.product.archived",
                    before_data=before_details,
                    after_data=self._audit_details(product),
                    ip_address=ip_address,
                )
            )
            self.uow.commit()
            return product
