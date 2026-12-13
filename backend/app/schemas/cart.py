"""Customer cart API contracts.

No request accepts customer_id, cart_id, unit price, or total.
"""

from __future__ import annotations

from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CartAvailability = Literal["available", "insufficient_stock", "out_of_stock", "inactive"]


class _Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("quantity", check_fields=False, mode="before")
    @classmethod
    def exact_quantity_input(cls, value: object) -> object:
        # Pydantic Decimal otherwise silently accepts binary float request data.
        if isinstance(value, (float, bool)):
            raise ValueError("Quantity must be a decimal string or integer, not a float/bool.")
        return value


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
        expected = (self.quantity * self.unit_price).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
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
    "empty_cart",
    "inactive_product",
    "out_of_stock",
    "insufficient_stock",
    "invalid_quantity",
    "unpriced_item",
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
        if any(
            blocker.variant_id not in item_ids
            for blocker in self.blockers
            if blocker.variant_id is not None
        ):
            raise ValueError("A quote blocker must reference one of its cart lines.")
        return self
