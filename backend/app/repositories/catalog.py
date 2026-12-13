"""Public and privileged catalog query repositories."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.orm import Session, selectinload

from app.models.catalog import Category, Product, ProductImage, ProductVariant
from app.models.views import VariantInventoryAvailability
from app.repositories.base import BaseRepository

CatalogSort = Literal["featured", "name_asc", "name_desc", "price_asc", "price_desc", "newest"]


def public_product_filters():
    """Shared public visibility policy for listings, counts and media."""
    return (
        Product.is_active.is_(True),
        Product.variants.any(ProductVariant.is_active.is_(True)),
        or_(
            Product.category_id.is_(None),
            Product.category.has(Category.is_active.is_(True)),
        ),
    )


def _literal_search(value: str, *columns):
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return or_(*(column.ilike(f"%{escaped}%", escape="\\") for column in columns))


class CategoryRepository(BaseRepository[Category]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, Category)

    def lock_hierarchy(self) -> None:
        """Serialize all category hierarchy writes across API workers (PostgreSQL xact lock)."""
        self.session.execute(text("SELECT pg_advisory_xact_lock(270810, 8202)"))

    def get_for_update(self, category_id: int) -> Category | None:
        return self.session.scalar(
            select(Category).where(Category.id == category_id).with_for_update()
        )

    def get_by_slug(self, slug: str) -> Category | None:
        return self.session.scalar(select(Category).where(Category.slug == slug))

    def list_admin(
        self,
        *,
        offset: int,
        limit: int,
        search: str | None,
        is_active: bool | None,
        parent_id: int | None,
        sort_by: str,
    ) -> tuple[list[Category], int]:
        conditions = []
        if search:
            conditions.append(_literal_search(search, Category.name, Category.slug))
        if is_active is not None:
            conditions.append(Category.is_active.is_(is_active))
        if parent_id is not None:
            conditions.append(Category.parent_id == parent_id)
        orderings = {
            "sort_order": (Category.sort_order, Category.name, Category.id),
            "name": (Category.name, Category.id),
            "newest": (Category.created_at.desc(), Category.id.desc()),
        }
        query = select(Category).where(*conditions)
        count = self.session.scalar(select(func.count(Category.id)).where(*conditions))
        records = self.session.scalars(
            query.order_by(*orderings[sort_by]).offset(offset).limit(limit)
        ).all()
        return list(records), int(count or 0)

    def get_children(self, parent_id: int) -> list[Category]:
        return list(
            self.session.scalars(
                select(Category).where(Category.parent_id == parent_id).order_by(Category.id)
            ).all()
        )

    def get_active_by_slug(self, slug: str) -> Category | None:
        statement = select(Category).where(
            Category.slug == slug,
            Category.is_active.is_(True),
        )
        return self.session.scalar(statement)

    def list_active(self) -> list[Category]:
        statement = (
            select(Category)
            .where(Category.is_active.is_(True))
            .order_by(Category.sort_order, Category.name, Category.id)
        )
        return list(self.session.scalars(statement).all())

    def list_active_with_product_counts(self) -> list[tuple[Category, int]]:
        counts = (
            select(
                Product.category_id.label("category_id"),
                func.count(Product.id).label("product_count"),
            )
            .where(
                Product.is_active.is_(True),
                Product.variants.any(ProductVariant.is_active.is_(True)),
            )
            .group_by(Product.category_id)
            .subquery()
        )
        statement = (
            select(Category, func.coalesce(counts.c.product_count, 0))
            .outerjoin(counts, counts.c.category_id == Category.id)
            .where(Category.is_active.is_(True))
            .order_by(Category.sort_order, Category.name, Category.id)
        )
        return [
            (category, int(count or 0)) for category, count in self.session.execute(statement).all()
        ]

    def list_active_children(self, parent_id: int) -> list[Category]:
        statement = (
            select(Category)
            .where(Category.parent_id == parent_id, Category.is_active.is_(True))
            .order_by(Category.sort_order, Category.name, Category.id)
        )
        return list(self.session.scalars(statement).all())

    def count_active_products(self, category_id: int) -> int:
        statement = select(func.count(Product.id)).where(
            Product.category_id == category_id,
            Product.is_active.is_(True),
            Product.variants.any(ProductVariant.is_active.is_(True)),
        )
        return int(self.session.scalar(statement) or 0)


class ProductRepository(BaseRepository[Product]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, Product)

    def lock_catalog_writes(self) -> None:
        """Share category hierarchy's advisory lock for product/category race safety.

        Do not permit category archival/reparenting to race product publication.
        All new category and product mutations take this xact-scoped lock first.
        """
        self.session.execute(text("SELECT pg_advisory_xact_lock(270810, 8202)"))

    @staticmethod
    def _admin_options():
        return (
            selectinload(Product.category),
            selectinload(Product.variants),
            selectinload(Product.images),
        )

    def get_admin_detail(self, product_id: int, *, for_update: bool = False) -> Product | None:
        query = select(Product).where(Product.id == product_id).options(*self._admin_options())
        if for_update:
            query = query.with_for_update(of=Product)
        return self.session.scalar(query)

    def get_by_slug(self, slug: str) -> Product | None:
        return self.session.scalar(select(Product).where(Product.slug == slug))

    def list_admin(
        self,
        *,
        offset: int,
        limit: int,
        search: str | None = None,
        category_id: int | None = None,
        is_active: bool | None = None,
        is_featured: bool | None = None,
        sort_by: str = "newest",
    ) -> tuple[list[Product], int]:
        conditions = []
        if search:
            conditions.append(_literal_search(search, Product.name, Product.slug, Product.brand))
        if category_id is not None:
            conditions.append(Product.category_id == category_id)
        if is_active is not None:
            conditions.append(Product.is_active.is_(is_active))
        if is_featured is not None:
            conditions.append(Product.is_featured.is_(is_featured))
        ordering = {
            "newest": (Product.created_at.desc(), Product.id.desc()),
            "name": (func.lower(Product.name), Product.id),
            "created_oldest": (Product.created_at, Product.id),
        }[sort_by]
        base = select(Product).where(*conditions)
        count = self.session.scalar(select(func.count(Product.id)).where(*conditions))
        records = (
            self.session.scalars(
                base.options(*self._admin_options()).order_by(*ordering).offset(offset).limit(limit)
            )
            .unique()
            .all()
        )
        return list(records), int(count or 0)

    @staticmethod
    def _detail_options():
        return (
            selectinload(Product.category),
            selectinload(Product.variants.and_(ProductVariant.is_active.is_(True))),
            selectinload(Product.images),
        )

    @staticmethod
    def _public_product_statement():
        return select(Product).where(*public_product_filters())

    def get_active_by_slug(self, slug: str) -> Product | None:
        statement = (
            self._public_product_statement()
            .where(Product.slug == slug)
            .options(*self._detail_options())
        )
        return self.session.scalar(statement)

    @staticmethod
    def _apply_filters(
        statement,
        *,
        category_slug: str | None = None,
        search: str | None = None,
        featured: bool | None = None,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
        in_stock: bool | None = None,
    ):
        if category_slug:
            statement = statement.join(Product.category).where(
                Category.slug == category_slug,
                Category.is_active.is_(True),
            )

        normalized_search = search.strip() if search else ""
        if normalized_search:
            statement = statement.where(
                _literal_search(
                    normalized_search,
                    Product.name,
                    Product.brand,
                    Product.description,
                )
            )

        if featured is not None:
            statement = statement.where(Product.is_featured.is_(featured))

        if min_price is not None or max_price is not None:
            variant_conditions = [ProductVariant.is_active.is_(True)]
            if min_price is not None:
                variant_conditions.append(ProductVariant.price >= min_price)
            if max_price is not None:
                variant_conditions.append(ProductVariant.price <= max_price)
            statement = statement.where(Product.variants.any(and_(*variant_conditions)))

        if in_stock is not None:
            available_variant_ids = select(VariantInventoryAvailability.variant_id).where(
                VariantInventoryAvailability.available_quantity > 0
            )
            has_stock = Product.variants.any(
                and_(
                    ProductVariant.is_active.is_(True),
                    ProductVariant.id.in_(available_variant_ids),
                )
            )
            statement = statement.where(has_stock if in_stock else ~has_stock)

        return statement

    @staticmethod
    def _price_expression():
        return (
            select(func.min(ProductVariant.price))
            .where(
                ProductVariant.product_id == Product.id,
                ProductVariant.is_active.is_(True),
            )
            .correlate(Product)
            .scalar_subquery()
        )

    def list_active(
        self,
        *,
        category_slug: str | None = None,
        search: str | None = None,
        featured: bool | None = None,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
        in_stock: bool | None = None,
        sort_by: CatalogSort = "featured",
        limit: int = 24,
        offset: int = 0,
    ) -> list[Product]:
        statement = self._apply_filters(
            self._public_product_statement(),
            category_slug=category_slug,
            search=search,
            featured=featured,
            min_price=min_price,
            max_price=max_price,
            in_stock=in_stock,
        )

        price = self._price_expression()
        if sort_by == "name_asc":
            ordering = (func.lower(Product.name), Product.id)
        elif sort_by == "name_desc":
            ordering = (func.lower(Product.name).desc(), Product.id)
        elif sort_by == "price_asc":
            ordering = (price.asc(), func.lower(Product.name), Product.id)
        elif sort_by == "price_desc":
            ordering = (price.desc(), func.lower(Product.name), Product.id)
        elif sort_by == "newest":
            ordering = (Product.created_at.desc(), Product.id.desc())
        else:
            ordering = (Product.is_featured.desc(), func.lower(Product.name), Product.id)

        statement = (
            statement.options(*self._detail_options())
            .order_by(*ordering)
            .offset(offset)
            .limit(limit)
        )
        return list(self.session.scalars(statement).unique().all())

    def count_active(
        self,
        *,
        category_slug: str | None = None,
        search: str | None = None,
        featured: bool | None = None,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
        in_stock: bool | None = None,
    ) -> int:
        statement = self._apply_filters(
            select(func.count(Product.id)).where(*public_product_filters()),
            category_slug=category_slug,
            search=search,
            featured=featured,
            min_price=min_price,
            max_price=max_price,
            in_stock=in_stock,
        )
        return int(self.session.scalar(statement) or 0)

    def get_available_quantities(self, variant_ids: list[int]) -> dict[int, Decimal]:
        if not variant_ids:
            return {}
        statement = select(
            VariantInventoryAvailability.variant_id,
            VariantInventoryAvailability.available_quantity,
        ).where(VariantInventoryAvailability.variant_id.in_(variant_ids))
        return {
            int(variant_id): Decimal(quantity)
            for variant_id, quantity in self.session.execute(statement).all()
        }


class ProductVariantRepository(BaseRepository[ProductVariant]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, ProductVariant)

    def list_for_product(self, product_id: int) -> list[ProductVariant]:
        return list(
            self.session.scalars(
                select(ProductVariant)
                .where(ProductVariant.product_id == product_id)
                .order_by(ProductVariant.is_default.desc(), ProductVariant.id)
            ).all()
        )

    def get_for_product(self, product_id: int, variant_id: int) -> ProductVariant | None:
        return self.session.scalar(
            select(ProductVariant).where(
                ProductVariant.product_id == product_id,
                ProductVariant.id == variant_id,
            )
        )

    def get_conflicting_sku(
        self, sku: str, *, exclude_id: int | None = None
    ) -> ProductVariant | None:
        query = select(ProductVariant).where(
            func.lower(func.btrim(ProductVariant.sku)) == sku.lower()
        )
        if exclude_id is not None:
            query = query.where(ProductVariant.id != exclude_id)
        return self.session.scalar(query)

    def get_conflicting_barcode(
        self, barcode: str, *, exclude_id: int | None = None
    ) -> ProductVariant | None:
        # Case-sensitive per the existing PostgreSQL barcode unique index.
        # Normalize surrounding whitespace for all new writes and account for
        # whitespace in historical rows when checking at the service boundary.
        query = select(ProductVariant).where(func.btrim(ProductVariant.barcode) == barcode)
        if exclude_id is not None:
            query = query.where(ProductVariant.id != exclude_id)
        return self.session.scalar(query)


class ProductImageRepository(BaseRepository[ProductImage]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, ProductImage)

    def list_for_product(self, product_id: int) -> list[ProductImage]:
        return list(
            self.session.scalars(
                select(ProductImage)
                .where(ProductImage.product_id == product_id)
                .order_by(ProductImage.sort_order, ProductImage.id)
            ).all()
        )

    def get_for_product(self, product_id: int, image_id: int) -> ProductImage | None:
        return self.session.scalar(
            select(ProductImage).where(
                ProductImage.product_id == product_id,
                ProductImage.id == image_id,
            )
        )

    def get_public_image(self, image_id: int) -> ProductImage | None:
        return self.session.scalar(
            select(ProductImage)
            .join(Product, ProductImage.product_id == Product.id)
            .where(ProductImage.id == image_id, *public_product_filters())
        )

    def count_key_references(self, key: str) -> int:
        return int(
            self.session.scalar(
                select(func.count(ProductImage.id)).where(
                    ProductImage.storage_key == key,
                )
            )
            or 0
        )

    def all_managed_keys(self) -> set[str]:
        return set(self.session.scalars(select(ProductImage.storage_key)).all())
