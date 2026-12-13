"""Public, read-only product catalog endpoints."""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.http import pagination_meta
from app.dependencies import get_catalog_service
from app.models.catalog import Category, Product
from app.repositories.catalog import CatalogSort
from app.schemas.catalog import (
    CategoryDetailData,
    CategoryDetailResponse,
    CategoryListItem,
    CategoryListResponse,
    CategoryReference,
    ProductDetailResponse,
    ProductImageRead,
    ProductListResponse,
    ProductRead,
    ProductVariantRead,
)
from app.services.catalog import CatalogService
from app.services.media_storage import LocalMediaStore

router = APIRouter()


def _category_reference(category: Category | None) -> CategoryReference | None:
    if category is None:
        return None
    return CategoryReference.model_validate(category)


def _category_item(category: Category, count: int) -> CategoryListItem:
    return CategoryListItem(
        **CategoryReference.model_validate(category).model_dump(),
        parent_id=category.parent_id,
        description=category.description,
        is_featured=category.is_featured,
        product_count=count,
    )


def _product_response(
    product: Product,
    available_quantities: dict[int, Decimal],
    currency_code: str,
    api_prefix: str = "/api/v1",
) -> ProductRead:
    variants = [
        ProductVariantRead(
            id=variant.id,
            variant_name=variant.variant_name,
            unit_code=variant.unit_code,
            package_content_quantity=variant.package_content_quantity,
            package_content_unit_code=variant.package_content_unit_code,
            price=variant.price,
            currency_code=currency_code,
            compare_at_price=variant.compare_at_price,
            allow_fractional_quantity=variant.allow_fractional_quantity,
            is_default=variant.is_default,
            available_quantity=available_quantities.get(variant.id, Decimal("0")),
            is_available=available_quantities.get(variant.id, Decimal("0")) > 0,
        )
        for variant in product.variants
        if variant.is_active
    ]
    return ProductRead(
        id=product.id,
        name=product.name,
        slug=product.slug,
        brand=product.brand,
        description=product.description,
        ingredients=product.ingredients,
        allergen_information=product.allergen_information,
        storage_instructions=product.storage_instructions,
        is_perishable=product.is_perishable,
        requires_expiry_tracking=product.requires_expiry_tracking,
        is_featured=product.is_featured,
        category=_category_reference(product.category),
        images=[
            ProductImageRead.model_validate(image).model_copy(
                update={
                    "url": f"{api_prefix}/media/product-images/{image.id}"
                    if LocalMediaStore.is_managed_key(image.storage_key)
                    else None
                }
            )
            for image in product.images
        ],
        variants=variants,
    )


@router.get(
    "/categories",
    response_model=CategoryListResponse,
    summary="List active grocery categories",
    description=(
        "Returns active categories and the number of active, sellable products in each category."
    ),
)
def list_categories(
    service: Annotated[CatalogService, Depends(get_catalog_service)],
    response: Response,
) -> CategoryListResponse:
    response.headers["Cache-Control"] = "no-store"
    categories = service.list_categories_with_counts()
    return CategoryListResponse(
        data=[_category_item(item.category, item.product_count) for item in categories]
    )


@router.get(
    "/categories/{slug}",
    response_model=CategoryDetailResponse,
    summary="Get an active category",
    description=(
        "Returns category information, active direct children and its active "
        "sellable product count."
    ),
)
def get_category(
    slug: str,
    service: Annotated[CatalogService, Depends(get_catalog_service)],
    response: Response,
) -> CategoryDetailResponse:
    response.headers["Cache-Control"] = "no-store"
    result = service.get_category_detail(slug)
    return CategoryDetailResponse(
        data=CategoryDetailData(
            **_category_item(result.category, result.product_count).model_dump(),
            children=[CategoryReference.model_validate(child) for child in result.children],
        )
    )


@router.get(
    "/products",
    response_model=ProductListResponse,
    summary="Browse and search grocery products",
    description=(
        "Returns active products with at least one active variant. Supports category, text, "
        "featured, price and stock filters, sorting and page-based pagination. "
        "Prices include the configured store currency code (BDT by default)."
    ),
)
def list_products(
    request: Request,
    service: Annotated[CatalogService, Depends(get_catalog_service)],
    response: Response,
    page: Annotated[int, Query(ge=1, le=100_000, description="One-based page number.")] = 1,
    page_size: Annotated[int, Query(ge=1, le=100, description="Maximum products per page.")] = 24,
    q: Annotated[
        str | None,
        Query(
            min_length=1,
            max_length=100,
            description="Search product name, brand or description.",
        ),
    ] = None,
    category: Annotated[
        str | None,
        Query(max_length=140, description="Active category slug."),
    ] = None,
    featured: bool | None = None,
    min_price: Annotated[Decimal | None, Query(ge=0)] = None,
    max_price: Annotated[Decimal | None, Query(ge=0)] = None,
    in_stock: bool | None = None,
    sort_by: CatalogSort = "featured",
) -> ProductListResponse:
    response.headers["Cache-Control"] = "no-store"
    offset = (page - 1) * page_size
    result = service.list_products(
        category_slug=category,
        search=q,
        featured=featured,
        min_price=min_price,
        max_price=max_price,
        in_stock=in_stock,
        sort_by=sort_by,
        limit=page_size,
        offset=offset,
    )
    return ProductListResponse(
        data=[
            _product_response(
                product,
                result.available_quantities,
                request.app.state.settings.store_currency_code,
                request.app.state.settings.api_v1_prefix,
            )
            for product in result.items
        ],
        pagination=pagination_meta(page, page_size, result.total),
    )


@router.get(
    "/products/{slug}",
    response_model=ProductDetailResponse,
    summary="Get an active product and its sellable variants",
    description=(
        "Returns public product details, images, active variants and batch-aware "
        "available quantities."
    ),
)
def get_product(
    slug: str,
    request: Request,
    service: Annotated[CatalogService, Depends(get_catalog_service)],
    response: Response,
) -> ProductDetailResponse:
    response.headers["Cache-Control"] = "no-store"
    product = service.get_product_detail(slug)
    variant_ids = [variant.id for variant in product.variants if variant.is_active]
    availability = service.get_product_availability(variant_ids)
    return ProductDetailResponse(
        data=_product_response(
            product,
            availability,
            request.app.state.settings.store_currency_code,
            request.app.state.settings.api_v1_prefix,
        )
    )
