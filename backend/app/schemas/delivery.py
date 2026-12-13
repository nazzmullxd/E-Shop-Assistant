"""MVP 05 delivery pricing, tracking and manager operations contracts."""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.cart import CartQuoteBlocker
from app.schemas.catalog import PaginationMeta


class DeliveryZoneQuoteRead(BaseModel):
    id: int
    code: str
    name: str


class CustomerCartDeliveryQuoteRead(BaseModel):
    """Address-specific, non-binding delivery quote; checkout recalculates under lock."""

    model_config = ConfigDict(extra="forbid")

    address_id: int
    serviceable: bool
    reason: str
    delivery_zone: DeliveryZoneQuoteRead | None = None
    currency: Literal["BDT"] = "BDT"
    subtotal_amount: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    delivery_fee: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    total_amount: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    minimum_order_amount: Decimal | None = Field(
        default=None, ge=0, max_digits=12, decimal_places=2
    )
    free_delivery_threshold: Decimal | None = Field(
        default=None, ge=0, max_digits=12, decimal_places=2
    )
    free_delivery_applied: bool = False
    meets_minimum_order: bool = False
    can_checkout: bool = False
    blockers: list[CartQuoteBlocker] = Field(default_factory=list)
    priced_at: datetime

    @model_validator(mode="after")
    def validate_quote(self) -> CustomerCartDeliveryQuoteRead:
        if self.priced_at.tzinfo is None or self.priced_at.utcoffset() is None:
            raise ValueError("Quote timestamps must be timezone-aware.")
        if not self.serviceable:
            if (
                self.delivery_zone is not None
                or self.delivery_fee is not None
                or self.total_amount is not None
            ):
                raise ValueError("An unserviceable quote cannot include a delivery zone or price.")
            if self.can_checkout:
                raise ValueError("An unserviceable address cannot be checkout eligible.")
        elif self.delivery_zone is None or self.delivery_fee is None or self.total_amount is None:
            raise ValueError("A serviceable quote requires an authoritative current fee.")
        if self.can_checkout and (self.blockers or not self.meets_minimum_order):
            raise ValueError("Checkout eligibility must agree with blockers and minimum order.")
        return self


class DeliveryZoneAdminRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: int
    name: str
    code: str
    description: str | None
    delivery_fee: Decimal
    free_delivery_threshold: Decimal | None
    minimum_order_amount: Decimal
    is_active: bool
    active_coverage_count: int = 0


class DeliveryZoneAdminListResponse(BaseModel):
    data: list[DeliveryZoneAdminRead]


class DeliveryZoneAdminResponse(BaseModel):
    data: DeliveryZoneAdminRead
    message: str | None = None


class DeliveryZonePriceUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    delivery_fee: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    free_delivery_threshold: Decimal | None = Field(
        default=None, ge=0, max_digits=12, decimal_places=2
    )
    minimum_order_amount: Decimal | None = Field(
        default=None, ge=0, max_digits=12, decimal_places=2
    )
    is_active: bool | None = None

    @field_validator(
        "delivery_fee", "free_delivery_threshold", "minimum_order_amount", mode="before"
    )
    @classmethod
    def exact_money_input(cls, value: object) -> object:
        if isinstance(value, (float, bool)):
            raise ValueError("Money must be supplied as a decimal string or integer, not a float.")
        return value

    @model_validator(mode="before")
    @classmethod
    def reject_null_non_nullable_values(cls, value: object) -> object:
        if isinstance(value, dict):
            for key in ("delivery_fee", "minimum_order_amount", "is_active"):
                if key in value and value[key] is None:
                    raise ValueError(f"{key} cannot be null.")
        return value

    @model_validator(mode="after")
    def require_changes(self) -> DeliveryZonePriceUpdateRequest:
        if not self.model_fields_set:
            raise ValueError("At least one delivery-zone field must be supplied.")
        return self


class OrderTrackingEventRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    previous_status: str | None
    status: str
    note: str | None
    occurred_at: datetime


class OrderTrackingRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: int
    order_number: str
    status: str
    payment_method: str | None
    payment_status: str
    delivery_fee: Decimal
    total_amount: Decimal
    currency: str
    placed_at: datetime
    last_updated_at: datetime
    events: list[OrderTrackingEventRead]


class OrderTrackingResponse(BaseModel):
    data: OrderTrackingRead


class DeliveryQueueItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: int
    order_number: str
    status: str
    recipient_name: str = Field(validation_alias="recipient_name_snapshot")
    recipient_phone: str = Field(validation_alias="recipient_phone_snapshot")
    address_line1: str = Field(validation_alias="address_line1_snapshot")
    area: str | None = Field(validation_alias="area_snapshot")
    city: str = Field(validation_alias="city_snapshot")
    postal_code: str | None = Field(validation_alias="postal_code_snapshot")
    delivery_fee: Decimal
    total_amount: Decimal
    currency: str
    created_at: datetime
    updated_at: datetime


class DeliveryQueueResponse(BaseModel):
    data: list[DeliveryQueueItemRead]
    pagination: PaginationMeta


class ManagerDeliveryStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["out_for_delivery", "delivered"]
    note: str | None = Field(default=None, max_length=500)
    cod_cash_collected: bool = False

    @field_validator("note")
    @classmethod
    def normalize_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = " ".join(value.split())
        return normalized or None

    @model_validator(mode="after")
    def validate_cash_collection(self) -> ManagerDeliveryStatusUpdateRequest:
        if self.status == "delivered" and not self.cod_cash_collected:
            raise ValueError("Confirm COD cash collection before marking the order delivered.")
        if self.status == "out_for_delivery" and self.cod_cash_collected:
            raise ValueError("Cash collection can only be confirmed when marking delivered.")
        return self


class CustomerAddressRead(BaseModel):
    """Safe address fields returned only to the owning customer."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    label: str | None = None
    recipient_name: str
    phone: str
    address_line1: str
    address_line2: str | None = None
    area: str | None = None
    city: str
    postal_code: str | None = None
    delivery_instructions: str | None = None
    is_default: bool
    created_at: datetime
    updated_at: datetime


class CustomerAddressPagination(PaginationMeta):
    pass


class CustomerAddressListResponse(BaseModel):
    data: list[CustomerAddressRead]
    pagination: CustomerAddressPagination


class CustomerAddressDetailResponse(BaseModel):
    data: CustomerAddressRead


class CustomerAddressCreateRequest(BaseModel):
    """Create a customer-owned address; no caller-supplied user ID is accepted."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    label: str | None = Field(default=None, max_length=60)
    recipient_name: str = Field(min_length=1, max_length=150)
    phone: str = Field(min_length=1, max_length=30)
    address_line1: str = Field(min_length=1, max_length=255)
    address_line2: str | None = Field(default=None, max_length=255)
    area: str | None = Field(default=None, max_length=120)
    city: str = Field(min_length=1, max_length=100)
    postal_code: str | None = Field(default=None, max_length=20)
    delivery_instructions: str | None = Field(default=None, max_length=1000)
    is_default: bool = False

    @field_validator("recipient_name", "address_line1", "city", mode="before")
    @classmethod
    def normalize_required_text(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("A nonempty text value is required.")
        value = " ".join(value.split())
        if not value or any(ord(c) < 32 for c in value):
            raise ValueError("A nonempty text value is required.")
        return value

    @field_validator("label", "address_line2", "area", "postal_code", mode="before")
    @classmethod
    def normalize_optional_text(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Text or null is required.")
        value = " ".join(value.split())
        return value or None

    @field_validator("phone", mode="before")
    @classmethod
    def normalize_phone(cls, value: object) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("A valid contact phone is required.")
        value = value.strip()
        if len(value) > 30 or not re.fullmatch(r"\+?[0-9][0-9\s().-]*", value):
            raise ValueError("Phone contains unsupported characters or formatting.")
        digits = "".join(c for c in value if c.isdigit())
        if not 7 <= len(digits) <= 15:
            raise ValueError("Phone must contain between 7 and 15 digits.")
        return ("+" if value.startswith("+") else "") + digits

    @field_validator("postal_code")
    @classmethod
    def validate_postal_code(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 -]{0,19}", value):
            raise ValueError("Postal code contains invalid characters.")
        return value

    @field_validator("delivery_instructions", mode="before")
    @classmethod
    def normalize_instructions(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Instructions must be text or null.")
        # Permit ordinary line breaks, but reject other control characters.
        value = value.strip()
        if any(ord(c) < 32 and c not in "\n\t\r" for c in value):
            raise ValueError("Instructions contain unsupported characters.")
        return value or None


class CustomerAddressUpdateRequest(CustomerAddressCreateRequest):
    """Partial update; setting the default is a separate Part 6 operation."""

    label: str | None = None
    recipient_name: str | None = None
    phone: str | None = None
    address_line1: str | None = None
    address_line2: str | None = None
    area: str | None = None
    city: str | None = None
    postal_code: str | None = None
    delivery_instructions: str | None = None
    is_default: bool = Field(default=False, exclude=True)

    @model_validator(mode="before")
    @classmethod
    def disallow_default_and_empty(cls, raw: object) -> object:
        if not isinstance(raw, dict) or not raw or "is_default" in raw:
            raise ValueError(
                "Supply editable address fields only; default selection uses a separate action."
            )
        if not any(
            name in raw
            for name in (
                "label",
                "recipient_name",
                "phone",
                "address_line1",
                "address_line2",
                "area",
                "city",
                "postal_code",
                "delivery_instructions",
            )
        ):
            raise ValueError("At least one editable address field is required.")
        for required in ("recipient_name", "phone", "address_line1", "city"):
            if required in raw and raw[required] is None:
                raise ValueError(f"{required} cannot be null.")
        return raw


class CustomerAddressServiceabilityCheckRequest(BaseModel):
    """A draft locality check; never accepts a caller-supplied account/zone ID."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    city: str = Field(min_length=1, max_length=100)
    area: str | None = Field(default=None, max_length=120)
    postal_code: str | None = Field(default=None, max_length=20)

    @field_validator("city", mode="before")
    @classmethod
    def validate_city(cls, value: object) -> str:
        return CustomerAddressCreateRequest.normalize_required_text(value)

    @field_validator("area", "postal_code", mode="before")
    @classmethod
    def validate_optional(cls, value: object) -> str | None:
        return CustomerAddressCreateRequest.normalize_optional_text(value)

    @field_validator("postal_code")
    @classmethod
    def validate_postal(cls, value: str | None) -> str | None:
        return CustomerAddressCreateRequest.validate_postal_code(value)

    @field_validator("area")
    @classmethod
    def reject_control_characters(cls, value: str | None) -> str | None:
        if value is not None and any(ord(c) < 32 for c in value):
            raise ValueError("Area contains unsupported control characters.")
        return value


class DeliveryZonePublicRead(BaseModel):
    id: int
    code: str
    name: str


class CustomerAddressServiceabilityRead(BaseModel):
    serviceable: bool
    reason: str
    delivery_zone: DeliveryZonePublicRead | None = None


class CustomerAddressServiceabilityResponse(BaseModel):
    data: CustomerAddressServiceabilityRead
