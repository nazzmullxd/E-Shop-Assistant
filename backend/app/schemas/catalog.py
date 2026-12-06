"""Pydantic contracts for the public grocery catalog API."""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class CategoryReference(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    image_url: str | None = None


class CategoryListItem(CategoryReference):
    parent_id: int | None = None
    description: str | None = None
    is_featured: bool
    product_count: int = Field(ge=0)


class CategoryDetailData(CategoryListItem):
    children: list[CategoryReference] = Field(default_factory=list)


class CategoryListResponse(BaseModel):
    data: list[CategoryListItem]


class CategoryDetailResponse(BaseModel):
    data: CategoryDetailData


class ProductImageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    # Never expose private filesystem/object-store keys in customer-facing payloads.
    # Public clients must use the explicitly authorized relative media URL.
    alt_text: str | None = None
    sort_order: int
    is_primary: bool
    url: str | None = None


class ProductVariantRead(BaseModel):
    id: int
    variant_name: str
    unit_code: str
    package_content_quantity: Decimal | None = None
    package_content_unit_code: str | None = None
    price: Decimal
    currency_code: str = Field(min_length=3, max_length=3)
    compare_at_price: Decimal | None = None
    allow_fractional_quantity: bool
    is_default: bool
    available_quantity: Decimal = Field(ge=0)
    is_available: bool


class ProductRead(BaseModel):
    id: int
    name: str
    slug: str
    brand: str | None = None
    description: str | None = None
    ingredients: str | None = None
    allergen_information: str | None = None
    storage_instructions: str | None = None
    is_perishable: bool
    requires_expiry_tracking: bool
    is_featured: bool
    category: CategoryReference | None = None
    images: list[ProductImageRead] = Field(default_factory=list)
    variants: list[ProductVariantRead] = Field(default_factory=list)


class PaginationMeta(BaseModel):
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    total_items: int = Field(ge=0)
    total_pages: int = Field(ge=0)
    has_next: bool
    has_previous: bool


class ProductListResponse(BaseModel):
    data: list[ProductRead]
    pagination: PaginationMeta


class ProductDetailResponse(BaseModel):
    data: ProductRead
