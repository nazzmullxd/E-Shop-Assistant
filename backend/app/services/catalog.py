"""Read-oriented public catalog use cases."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from app.errors import (
    InvalidCatalogFilterError,
    InvalidPaginationError,
    ResourceNotFoundError,
)
from app.models.catalog import Category, Product
from app.repositories.catalog import CatalogSort, CategoryRepository, ProductRepository


@dataclass(frozen=True, slots=True)
class CategoryWithCount:
    category: Category
    product_count: int


@dataclass(frozen=True, slots=True)
class CategoryDetail:
    category: Category
    children: list[Category]
    product_count: int


@dataclass(frozen=True, slots=True)
class ProductPage:
    items: list[Product]
    total: int
    limit: int
    offset: int
    available_quantities: dict[int, Decimal] = field(default_factory=dict)


class CatalogService:
    """Coordinates catalog repositories and applies public catalog rules."""

    def __init__(
        self,
        *,
        products: ProductRepository,
        categories: CategoryRepository,
    ) -> None:
        self.products = products
        self.categories = categories

    def get_product_detail(self, slug: str) -> Product:
        product = self.products.get_active_by_slug(slug)
        if product is None:
            raise ResourceNotFoundError("Product")
        return product

    def get_product_availability(self, variant_ids: list[int]) -> dict[int, Decimal]:
        return self.products.get_available_quantities(variant_ids)

    def list_categories(self) -> list[Category]:
        return self.categories.list_active()

    def list_categories_with_counts(self) -> list[CategoryWithCount]:
        return [
            CategoryWithCount(category=category, product_count=count)
            for category, count in self.categories.list_active_with_product_counts()
        ]

    def get_category_detail(self, slug: str) -> CategoryDetail:
        category = self.categories.get_active_by_slug(slug)
        if category is None:
            raise ResourceNotFoundError("Category")
        return CategoryDetail(
            category=category,
            children=self.categories.list_active_children(category.id),
            product_count=self.categories.count_active_products(category.id),
        )

    def list_products(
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
    ) -> ProductPage:
        if not 1 <= limit <= 100:
            raise InvalidPaginationError("page_size must be between 1 and 100")
        if offset < 0:
            raise InvalidPaginationError("offset cannot be negative")
        if min_price is not None and min_price < 0:
            raise InvalidCatalogFilterError("min_price cannot be negative")
        if max_price is not None and max_price < 0:
            raise InvalidCatalogFilterError("max_price cannot be negative")
        if min_price is not None and max_price is not None and min_price > max_price:
            raise InvalidCatalogFilterError("min_price cannot be greater than max_price")
        if category_slug and self.categories.get_active_by_slug(category_slug) is None:
            raise ResourceNotFoundError("Category")

        filters = dict(
            category_slug=category_slug,
            search=search,
            featured=featured,
            min_price=min_price,
            max_price=max_price,
            in_stock=in_stock,
        )
        items = self.products.list_active(**filters, sort_by=sort_by, limit=limit, offset=offset)
        total = self.products.count_active(**filters)
        variant_ids = [variant.id for product in items for variant in product.variants]
        available_quantities = self.products.get_available_quantities(variant_ids)
        return ProductPage(
            items=items,
            total=total,
            limit=limit,
            offset=offset,
            available_quantities=available_quantities,
        )
