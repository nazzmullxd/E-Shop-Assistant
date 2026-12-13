"""Administrative catalog request and response contracts."""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.catalog import PaginationMeta


class CategoryAdminRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    parent_id: int | None
    name: str
    slug: str
    description: str | None
    image_url: str | None
    sort_order: int
    is_featured: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime


class CategoryAdminResponse(BaseModel):
    data: CategoryAdminRead


class CategoryAdminListResponse(BaseModel):
    data: list[CategoryAdminRead]
    pagination: PaginationMeta


class ProductAdminCategory(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    is_active: bool


class ProductAdminVariant(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    sku: str | None
    barcode: str | None
    variant_name: str
    unit_code: str
    package_content_quantity: Decimal | None
    package_content_unit_code: str | None
    price: Decimal
    compare_at_price: Decimal | None
    reorder_level: Decimal
    allow_fractional_quantity: bool
    is_default: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ProductAdminImage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    storage_key: str  # An opaque storage identifier, not a browser URL.
    preview_url: str | None = None
    alt_text: str | None
    sort_order: int
    is_primary: bool
    created_at: datetime


class ProductAdminRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category_id: int | None
    name: str
    slug: str
    brand: str | None
    description: str | None
    ingredients: str | None
    allergen_information: str | None
    storage_instructions: str | None
    is_perishable: bool
    requires_expiry_tracking: bool
    is_featured: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime
    category: ProductAdminCategory | None = None
    variants: list[ProductAdminVariant] = Field(default_factory=list)
    images: list[ProductAdminImage] = Field(default_factory=list)


class ProductAdminResponse(BaseModel):
    data: ProductAdminRead


class ProductAdminListResponse(BaseModel):
    data: list[ProductAdminRead]
    pagination: PaginationMeta


Slug = str

UnitCode = Literal["piece", "pack", "dozen", "g", "kg", "ml", "l", "bottle", "can", "box"]

PackageUnitCode = Literal["piece", "g", "kg", "ml", "l"]

_SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class _StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("name", "variant_name", check_fields=False)
    @classmethod
    def normalize_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Name must not be blank.")
        return value

    @field_validator("slug", check_fields=False)
    @classmethod
    def validate_slug(cls, value: str) -> str:
        if not _SLUG_PATTERN.fullmatch(value):
            raise ValueError("Slug must be lowercase kebab-case without surrounding hyphens.")
        return value

    @field_validator("sku", "barcode", check_fields=False)
    @classmethod
    def normalize_identifier(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Identifier cannot be blank.")
        return cleaned


class _PatchRequest(_StrictRequest):
    """Reject explicit null on required persisted columns while allowing omitted PATCH keys."""

    non_nullable_patch_fields: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode="before")
    @classmethod
    def reject_null_for_non_nullable_fields(cls, value: object) -> object:
        if isinstance(value, dict):
            for field in cls.non_nullable_patch_fields:
                if field in value and value[field] is None:
                    raise ValueError(f"{field} may not be null.")
        return value


class CategoryCreateRequest(_StrictRequest):
    name: str = Field(min_length=1, max_length=120)
    slug: Slug = Field(min_length=1, max_length=140)
    parent_id: int | None = Field(default=None, gt=0)
    description: str | None = Field(default=None, max_length=4000)
    image_url: str | None = Field(default=None, max_length=2048)
    sort_order: int = 0
    is_featured: bool = False
    is_active: bool = False


class CategoryUpdateRequest(_PatchRequest):
    non_nullable_patch_fields: ClassVar[frozenset[str]] = frozenset(
        {"name", "sort_order", "is_featured", "is_active"}
    )

    name: str | None = Field(default=None, min_length=1, max_length=120)
    parent_id: int | None = Field(default=None, gt=0)
    description: str | None = Field(default=None, max_length=4000)
    image_url: str | None = Field(default=None, max_length=2048)
    sort_order: int | None = None
    is_featured: bool | None = None
    is_active: bool | None = None


class ProductCreateRequest(_StrictRequest):
    name: str = Field(min_length=1, max_length=180)
    slug: Slug = Field(min_length=1, max_length=200)
    category_id: int | None = Field(default=None, gt=0)
    brand: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=12000)
    ingredients: str | None = Field(default=None, max_length=12000)
    allergen_information: str | None = Field(default=None, max_length=12000)
    storage_instructions: str | None = Field(default=None, max_length=12000)
    is_perishable: bool = False
    requires_expiry_tracking: bool = False
    is_featured: bool = False


class ProductUpdateRequest(_PatchRequest):
    non_nullable_patch_fields: ClassVar[frozenset[str]] = frozenset(
        {"name", "is_perishable", "requires_expiry_tracking", "is_featured"}
    )

    name: str | None = Field(default=None, min_length=1, max_length=180)
    category_id: int | None = Field(default=None, gt=0)
    brand: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=12000)
    ingredients: str | None = Field(default=None, max_length=12000)
    allergen_information: str | None = Field(default=None, max_length=12000)
    storage_instructions: str | None = Field(default=None, max_length=12000)
    is_perishable: bool | None = None
    requires_expiry_tracking: bool | None = None
    is_featured: bool | None = None


class ProductAvailabilityUpdateRequest(_StrictRequest):
    is_active: bool


class VariantCreateRequest(_StrictRequest):
    sku: str = Field(min_length=1, max_length=80)
    barcode: str | None = Field(default=None, min_length=1, max_length=80)
    variant_name: str = Field(min_length=1, max_length=150)
    unit_code: UnitCode
    package_content_quantity: Decimal | None = Field(
        default=None, gt=0, max_digits=12, decimal_places=3
    )
    package_content_unit_code: PackageUnitCode | None = None
    price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    compare_at_price: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    reorder_level: Decimal = Field(default=Decimal("0"), ge=0, max_digits=12, decimal_places=3)
    allow_fractional_quantity: bool = False
    is_default: bool = False
    is_active: bool = False

    @model_validator(mode="after")
    def validate_package_and_price(self) -> VariantCreateRequest:
        if (self.package_content_quantity is None) != (self.package_content_unit_code is None):
            raise ValueError("Package quantity and unit must be supplied together.")
        if self.unit_code == "pack" and self.package_content_quantity is None:
            raise ValueError("Pack variants require package content quantity and unit.")
        if self.compare_at_price is not None and self.compare_at_price < self.price:
            raise ValueError("Compare-at price cannot be lower than price.")
        return self


class VariantUpdateRequest(_PatchRequest):
    non_nullable_patch_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "sku",
            "variant_name",
            "unit_code",
            "price",
            "reorder_level",
            "allow_fractional_quantity",
            "is_default",
            "is_active",
        }
    )

    sku: str | None = Field(default=None, min_length=1, max_length=80)
    barcode: str | None = Field(default=None, min_length=1, max_length=80)
    variant_name: str | None = Field(default=None, min_length=1, max_length=150)
    unit_code: UnitCode | None = None
    package_content_quantity: Decimal | None = Field(
        default=None, gt=0, max_digits=12, decimal_places=3
    )
    package_content_unit_code: PackageUnitCode | None = None
    price: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    compare_at_price: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    reorder_level: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=3)
    allow_fractional_quantity: bool | None = None
    is_default: bool | None = None
    is_active: bool | None = None


class ProductImageMetadataUpdateRequest(_PatchRequest):
    non_nullable_patch_fields: ClassVar[frozenset[str]] = frozenset({"sort_order", "is_primary"})

    alt_text: str | None = Field(default=None, max_length=255)
    sort_order: int | None = None
    is_primary: bool | None = None
