"""Customer cart API contracts (MVP-01), plus deferred coupon contract models.

Cart endpoints are active. Coupon contracts remain unregistered and post-MVP.
No request accepts customer_id, cart_id, unit price, or total.
"""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CartAvailability = Literal["available", "insufficient_stock", "out_of_stock", "inactive"]
DiscountType = Literal["fixed", "percentage"]
CouponPreviewReason = Literal[
    "empty_cart", "minimum_not_met", "invalid_or_unavailable", "cart_ineligible"
]
COUPON_CODE_PATTERN = re.compile(r"[A-Z0-9][A-Z0-9_-]{0,59}\Z", re.ASCII)


class _Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("quantity", check_fields=False, mode="before")
    @classmethod
    def exact_quantity_input(cls, value: object) -> object:
        # Pydantic Decimal otherwise silently accepts binary float request data.
        if isinstance(value, (float, bool)):
            raise ValueError("Quantity must be a decimal string or integer, not a float/bool.")
        return value

    @field_validator(
        "discount_value", "minimum_order_amount", check_fields=False, mode="before"
    )
    @classmethod
    def exact_money_input(cls, value: object) -> object:
        if isinstance(value, (float, bool)):
            raise ValueError("Money must be a decimal string or integer, not a float/bool.")
        return value

    @field_validator("starts_at", "ends_at", check_fields=False)
    @classmethod
    def timezone_aware_window(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("Coupon timestamps must carry an explicit timezone offset.")
        return value

    @field_validator("code", check_fields=False)
    @classmethod
    def normalize_coupon_code(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not COUPON_CODE_PATTERN.fullmatch(normalized):
            raise ValueError("Coupon code must be 1–60 ASCII letters, digits, '-' or '_'.")
        return normalized


class CartItemUpsertRequest(_Contract):
    """PUT items/{variant_id} sets an ABSOLUTE requested quantity (retry-safe)."""

    quantity: Decimal = Field(gt=0, max_digits=12, decimal_places=3, allow_inf_nan=False)


class CartItemRead(_Contract):
    """Server-assembled current price and availability projection, not a price lock."""

    variant_id: int = Field(gt=0)
    product_id: int = Field(gt=0)
    product_name: str
    variant_name: str
    unit_code: str
    quantity: Decimal = Field(gt=0, max_digits=12, decimal_places=3)
    currency: Literal["BDT"] = "BDT"
    unit_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    line_total: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    availability: CartAvailability
    available_quantity: Decimal = Field(ge=0, max_digits=12, decimal_places=3)

    @model_validator(mode="after")
    def authoritative_line_invariants(self) -> CartItemRead:
        expected = (self.quantity * self.unit_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if self.line_total != expected:
            raise ValueError("Line total must be calculated from server-side price and quantity.")
        if self.availability == "available" and self.available_quantity < self.quantity:
            raise ValueError("A purchasable line must have sufficient currently available stock.")
        return self


class CartRead(_Contract):
    """GET may return an ephemeral empty projection when no active cart row exists."""

    cart_id: int | None = Field(default=None, gt=0)
    status: Literal["active"] = "active"
    currency: Literal["BDT"] = "BDT"
    items: list[CartItemRead] = Field(default_factory=list)
    subtotal_amount: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=12, decimal_places=2)
    can_checkout: bool = False
    priced_at: datetime

    @field_validator("priced_at")
    @classmethod
    def priced_at_must_have_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Quote times must be timezone-aware.")
        return value

    @model_validator(mode="after")
    def validate_empty_cart(self) -> CartRead:
        if self.cart_id is None and self.items:
            raise ValueError("An ephemeral empty cart cannot contain persisted items.")
        if not self.items and self.can_checkout:
            raise ValueError("An empty cart cannot be checked out.")
        if self.can_checkout and any(item.availability != "available" for item in self.items):
            raise ValueError("A cart containing unavailable items cannot be checked out.")
        if self.subtotal_amount != sum((line.line_total for line in self.items), Decimal("0")):
            raise ValueError("Cart subtotal must equal its server-priced line totals.")
        return self


CartQuoteBlockerCode = Literal[
    "empty_cart", "inactive_product", "out_of_stock", "insufficient_stock",
    "invalid_quantity", "unpriced_item",
]


class CartQuoteBlocker(BaseModel):
    """A safe, client-actionable reason why a merchandise cart cannot check out."""

    model_config = ConfigDict(extra="forbid")

    code: CartQuoteBlockerCode
    variant_id: int | None = Field(default=None, gt=0)
    message: str = Field(min_length=1, max_length=180)

    @model_validator(mode="after")
    def require_line_id_for_line_blockers(self) -> CartQuoteBlocker:
        if (self.code == "empty_cart") != (self.variant_id is None):
            raise ValueError("Only an empty_cart blocker may omit a variant ID.")
        return self


class CartQuoteRead(CartRead):
    """Read-only merchandise quote. Delivery/checkout fees are NOT included.

    This is a snapshot, not a price lock or a guarantee of inventory at checkout.
    """

    blockers: list[CartQuoteBlocker] = Field(default_factory=list)
    delivery_fee_included: Literal[False] = False

    @model_validator(mode="after")
    def checkout_readiness_consistent(self) -> CartQuoteRead:
        if self.can_checkout == bool(self.blockers):
            raise ValueError("Checkout eligibility must agree with quote blockers.")
        if not self.items and (len(self.blockers) != 1 or self.blockers[0].code != "empty_cart"):
            raise ValueError("An empty quote requires the empty_cart blocker.")
        if self.items and any(blocker.code == "empty_cart" for blocker in self.blockers):
            raise ValueError("A populated quote cannot have an empty_cart blocker.")
        item_ids = {item.variant_id for item in self.items}
        if any(blocker.variant_id not in item_ids for blocker in self.blockers if blocker.variant_id is not None):
            raise ValueError("A quote blocker must reference one of its cart lines.")
        return self


class CouponCreateRequest(_Contract):
    """Staff-only future contract; new coupons default inactive."""

    code: str = Field(min_length=1, max_length=60)
    description: str | None = Field(default=None, max_length=255)
    discount_type: DiscountType
    discount_value: Decimal = Field(gt=0, max_digits=12, decimal_places=2, allow_inf_nan=False)
    minimum_order_amount: Decimal = Field(default=Decimal("0"), ge=0, max_digits=12, decimal_places=2, allow_inf_nan=False)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    usage_limit: int | None = Field(default=None, gt=0)
    per_user_limit: int | None = Field(default=None, gt=0)
    is_active: bool = False

    @model_validator(mode="after")
    def validate_discount_and_window(self) -> CouponCreateRequest:
        if self.discount_type == "percentage" and self.discount_value > 100:
            raise ValueError("Percentage discounts cannot exceed 100.")
        if self.starts_at is not None and self.ends_at is not None and self.ends_at <= self.starts_at:
            raise ValueError("The end timestamp must follow the start timestamp.")
        return self


class CouponUpdateRequest(_Contract):
    """PATCH; unset is not the same as explicit null for persisted non-null columns."""

    code: str | None = Field(default=None, min_length=1, max_length=60)
    description: str | None = Field(default=None, max_length=255)
    discount_type: DiscountType | None = None
    discount_value: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2, allow_inf_nan=False)
    minimum_order_amount: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2, allow_inf_nan=False)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    usage_limit: int | None = Field(default=None, gt=0)
    per_user_limit: int | None = Field(default=None, gt=0)
    is_active: bool | None = None

    @model_validator(mode="before")
    @classmethod
    def reject_non_nullable_nulls(cls, value: object) -> object:
        if isinstance(value, dict):
            for key in ("code", "discount_type", "discount_value", "minimum_order_amount", "is_active"):
                if key in value and value[key] is None:
                    raise ValueError(f"{key} cannot be null.")
        return value

    @model_validator(mode="after")
    def validate_supplied_values(self) -> CouponUpdateRequest:
        if not self.model_fields_set:
            raise ValueError("At least one field is required for an update.")
        if self.discount_type == "percentage" and self.discount_value is not None and self.discount_value > 100:
            raise ValueError("Percentage discounts cannot exceed 100.")
        if self.starts_at is not None and self.ends_at is not None and self.ends_at <= self.starts_at:
            raise ValueError("The end timestamp must follow the start timestamp.")
        # Service must ALSO validate the complete persisted+patch state (cross-field rules).
        return self


class CouponAdminRead(_Contract):
    """Staff-only current persisted coupon state; never used in customer previews."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: int = Field(gt=0)
    code: str = Field(min_length=1, max_length=60)
    description: str | None = None
    discount_type: DiscountType
    discount_value: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    minimum_order_amount: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    usage_limit: int | None = Field(default=None, gt=0)
    per_user_limit: int | None = Field(default=None, gt=0)
    used_count: int = Field(ge=0)
    is_active: bool
    created_at: datetime
    updated_at: datetime


class CouponListQuery(_Contract):
    page: int = Field(default=1, ge=1, le=100_000)
    page_size: int = Field(default=20, ge=1, le=100)
    is_active: bool | None = None


class CouponAdminListRead(_Contract):
    """Staff-only paginated response."""

    data: list[CouponAdminRead] = Field(default_factory=list)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    total_items: int = Field(ge=0)


class CouponPreviewRequest(_Contract):
    """Customer supplies ONLY a code; server reads actual cart/current price."""

    code: str = Field(min_length=1, max_length=60)


class CouponPreviewRead(_Contract):
    """Preview is provisional; it is NOT a redemption or checkout promise."""

    eligible: bool
    reason: CouponPreviewReason | None = None
    currency: Literal["BDT"] = "BDT"
    subtotal_amount: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    discount_amount: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    total_amount: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    quoted_at: datetime

    @field_validator("quoted_at")
    @classmethod
    def quoted_at_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Quote times must be timezone-aware.")
        return value

    @model_validator(mode="after")
    def quote_invariants(self) -> CouponPreviewRead:
        if self.discount_amount > self.subtotal_amount:
            raise ValueError("A coupon cannot discount more than the merchandise subtotal.")
        if self.total_amount != self.subtotal_amount - self.discount_amount:
            raise ValueError("Preview total must equal subtotal minus discount.")
        if not self.eligible and self.discount_amount != Decimal("0"):
            raise ValueError("An ineligible preview cannot grant a discount.")
        if self.eligible and self.discount_amount <= Decimal("0"):
            raise ValueError("An eligible coupon preview must apply a positive discount.")
        if self.eligible and self.reason is not None:
            raise ValueError("Eligible coupons cannot have an ineligibility reason.")
        if not self.eligible and self.reason is None:
            raise ValueError("An ineligible preview needs a safe reason code.")
        return self
