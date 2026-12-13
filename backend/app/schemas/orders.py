"""Customer and manager order and COD checkout API contracts."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.catalog import PaginationMeta

OrderStatusFilter = Literal[
    "pending",
    "confirmed",
    "processing",
    "packed",
    "out_for_delivery",
    "delivered",
    "cancelled",
    "failed_delivery",
]
ManagerOrderStatus = Literal["confirmed", "processing", "packed", "out_for_delivery", "delivered"]


class OrderItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: int
    product_name: str = Field(validation_alias="product_name_snapshot")
    variant_name: str | None = Field(validation_alias="variant_name_snapshot")
    sku: str | None = Field(validation_alias="sku_snapshot")
    unit_code: str = Field(validation_alias="unit_code_snapshot")
    package_content: str | None = Field(validation_alias="package_content_snapshot")
    quantity: Decimal
    unit_price: Decimal
    line_total: Decimal


class OrderStatusHistoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    old_status: str | None
    new_status: str
    note: str | None
    created_at: datetime


class OrderSummaryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: int
    order_number: str
    status: str
    payment_method: str | None
    payment_status: str
    paid_amount: Decimal
    subtotal_amount: Decimal
    discount_amount: Decimal
    delivery_fee: Decimal
    total_amount: Decimal
    currency: str
    created_at: datetime
    updated_at: datetime
    items: list[OrderItemRead]


class CustomerOrderDetailRead(OrderSummaryRead):
    address_id: int | None
    delivery_zone_id: int | None
    recipient_name: str = Field(validation_alias="recipient_name_snapshot")
    recipient_phone: str = Field(validation_alias="recipient_phone_snapshot")
    address_line1: str = Field(validation_alias="address_line1_snapshot")
    address_line2: str | None = Field(validation_alias="address_line2_snapshot")
    area: str | None = Field(validation_alias="area_snapshot")
    city: str = Field(validation_alias="city_snapshot")
    postal_code: str | None = Field(validation_alias="postal_code_snapshot")
    delivery_instructions: str | None
    customer_note: str | None
    cancelled_at: datetime | None
    status_history: list[OrderStatusHistoryRead]


class AdminOrderSummaryRead(OrderSummaryRead):
    customer_id: int


class AdminOrderDetailRead(AdminOrderSummaryRead):
    address_id: int | None
    delivery_zone_id: int | None
    recipient_name: str = Field(validation_alias="recipient_name_snapshot")
    recipient_phone: str = Field(validation_alias="recipient_phone_snapshot")
    address_line1: str = Field(validation_alias="address_line1_snapshot")
    address_line2: str | None = Field(validation_alias="address_line2_snapshot")
    area: str | None = Field(validation_alias="area_snapshot")
    city: str = Field(validation_alias="city_snapshot")
    postal_code: str | None = Field(validation_alias="postal_code_snapshot")
    delivery_instructions: str | None
    customer_note: str | None
    cancelled_at: datetime | None
    status_history: list[OrderStatusHistoryRead]


class OrderPageResponse(BaseModel):
    data: list[OrderSummaryRead]
    pagination: PaginationMeta


class AdminOrderPageResponse(BaseModel):
    data: list[AdminOrderSummaryRead]
    pagination: PaginationMeta


class CustomerOrderResponse(BaseModel):
    data: CustomerOrderDetailRead
    message: str | None = None


class AdminOrderResponse(BaseModel):
    data: AdminOrderDetailRead
    message: str | None = None


class ManagerOrderStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ManagerOrderStatus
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
    def validate_cod_collection(self) -> ManagerOrderStatusUpdateRequest:
        if self.status == "delivered" and not self.cod_cash_collected:
            raise ValueError("Confirm COD cash collection before marking the order delivered.")
        if self.status != "delivered" and self.cod_cash_collected:
            raise ValueError("COD cash collection can only be confirmed with delivered status.")
        return self


class ManagerOrderCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if len(normalized) < 3:
            raise ValueError("A meaningful cancellation reason is required.")
        return normalized


class CODCheckoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    address_id: int = Field(gt=0)
    customer_note: str | None = Field(default=None, max_length=1000)

    @field_validator("customer_note")
    @classmethod
    def clean_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class CheckoutOrderItemRead(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_name: str
    variant_name: str | None
    sku: str | None
    quantity: Decimal
    unit_code: str
    unit_price: Decimal
    line_total: Decimal


class CODCheckoutResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: int
    order_number: str
    status: str
    payment_method: Literal["cod"]
    payment_status: str
    currency: Literal["BDT"] = "BDT"
    address_id: int | None
    delivery_zone_id: int | None
    subtotal_amount: Decimal
    delivery_fee: Decimal
    total_amount: Decimal
    items: list[CheckoutOrderItemRead]
    created_at: datetime
    replayed: bool = False
