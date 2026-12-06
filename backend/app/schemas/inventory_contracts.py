"""Inventory request/response contracts for Phases 9.1–9.4.

Receiving and adjustment contracts are exposed in staff-only inventory APIs.
Reservation commands are internal checkout/worker primitives and deliberately
are not registered as public HTTP request routes. Database invariants remain
the final integrity boundary.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


from app.schemas.catalog import PaginationMeta


PositiveQuantity = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=3)]
SignedQuantity = Annotated[Decimal, Field(max_digits=12, decimal_places=3)]
NonNegativeQuantity = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=3)]
BatchStatus = Literal["available", "quarantined", "expired", "closed"]
AdjustmentKind = Literal["adjustment_in", "adjustment_out", "damage", "expiry_writeoff"]
ReservationCloseKind = Literal["consumed", "released", "expired"]

_BATCH_CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9._-]*$")


class _InventoryContract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("quantity", "reserved_quantity", "quantity_delta", check_fields=False, mode="before")
    @classmethod
    def reject_binary_floats(cls, value: object) -> object:
        """Require integer, Decimal or decimal-string quantities, not binary floats."""
        if isinstance(value, (float, bool)):
            raise ValueError("Quantity must be a decimal string or Decimal, never a float/bool.")
        return value


class StockReceiptRequest(_InventoryContract):
    """Planned POST /admin/inventory/variants/{variant_id}/batches (Part 9.2)."""

    quantity: PositiveQuantity
    batch_code: str | None = Field(default=None, max_length=100)
    expiry_date: date | None = None
    supplier_reference: str | None = Field(default=None, max_length=150)
    status: Literal["available", "quarantined"] = "available"

    @field_validator("batch_code")
    @classmethod
    def normalize_batch_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().upper()
        if len(normalized) > 100 or not _BATCH_CODE_RE.fullmatch(normalized):
            raise ValueError("Batch code must contain only letters, digits, '.', '_' or '-'.")
        return normalized

    @field_validator("supplier_reference")
    @classmethod
    def clean_supplier_reference(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = " ".join(value.split())
        if not normalized or len(normalized) > 150:
            raise ValueError("Supplier reference must not be blank and must fit 150 characters.")
        return normalized


class StockAdjustmentRequest(_InventoryContract):
    """Planned POST /admin/inventory/batches/{batch_id}/adjustments (Part 9.3)."""

    movement_type: AdjustmentKind
    quantity: PositiveQuantity  # direction follows movement_type; caller never writes balance
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if len(normalized) < 3:
            raise ValueError("A meaningful adjustment reason is required.")
        return normalized

    @property
    def signed_delta(self) -> Decimal:
        if self.movement_type == "adjustment_in":
            return self.quantity
        return -self.quantity


class BatchStatusChangeRequest(_InventoryContract):
    """Planned PATCH /admin/inventory/batches/{batch_id}/status (Part 9.3)."""

    status: BatchStatus
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if len(normalized) < 3:
            raise ValueError("A meaningful status-change reason is required.")
        return normalized


class StockReservationCommand(_InventoryContract):
    """Internal checkout command; implemented in Part 9.4, never public HTTP."""

    order_item_id: int = Field(gt=0)
    quantity: PositiveQuantity
    expires_at: AwareDatetime


class ReservationCloseCommand(_InventoryContract):
    """Internal whole-order-item close command implemented in Part 9.4."""

    reservation_id: int = Field(gt=0)
    action: ReservationCloseKind


class InventoryBatchListQuery(_InventoryContract):
    """Proposed inventory reporting query parameters (Part 9.5)."""

    page: int = Field(default=1, ge=1)
    per_page: int = Field(default=20, ge=1, le=100)
    status: BatchStatus | None = None
    expiring_before: date | None = None


class InventoryMovementListQuery(_InventoryContract):
    """Proposed staff-only ledger query filters (Part 9.5)."""

    page: int = Field(default=1, ge=1)
    per_page: int = Field(default=20, ge=1, le=100)
    variant_id: int | None = Field(default=None, gt=0)
    batch_id: int | None = Field(default=None, gt=0)
    from_date: date | None = None
    to_date: date | None = None

    @model_validator(mode="after")
    def check_date_range(self) -> InventoryMovementListQuery:
        if self.from_date is not None and self.to_date is not None and self.from_date > self.to_date:
            raise ValueError("from_date must not be after to_date.")
        return self


class InventoryBatchRead(_InventoryContract):
    """Staff-only planned batch projection; does not imply public stock details."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: int
    variant_id: int
    batch_code: str | None
    received_quantity: PositiveQuantity
    remaining_quantity: NonNegativeQuantity
    received_at: datetime
    expiry_date: date | None
    status: BatchStatus
    supplier_reference: str | None
    created_at: datetime


class InventoryMovementRead(_InventoryContract):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: int
    variant_id: int
    batch_id: int
    movement_type: Literal[
        "opening_balance", "receipt", "sale", "adjustment_in", "adjustment_out",
        "cancellation_return", "return_received", "damage", "expiry_writeoff",
    ]
    quantity_delta: SignedQuantity
    quantity_after: NonNegativeQuantity
    reason: str | None
    order_id: int | None
    order_item_id: int | None
    actor_user_id: int | None
    created_at: datetime

    @field_validator("quantity_delta")
    @classmethod
    def nonzero_delta(cls, value: Decimal) -> Decimal:
        if value == 0:
            raise ValueError("Movement delta must not be zero.")
        return value


class InventoryAvailabilityRead(_InventoryContract):
    """Maps fields of the existing variant_inventory_availability PostgreSQL view."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    variant_id: int
    available_quantity: NonNegativeQuantity
    quarantined_quantity: NonNegativeQuantity
    expired_unreconciled_quantity: NonNegativeQuantity
    next_expiry_date: date | None


class StockReceiptResult(_InventoryContract):
    """Original receipt snapshot; replayed marks a recovered response."""

    batch: InventoryBatchRead
    movement: InventoryMovementRead
    replayed: bool = False


class StockReceiptResponse(_InventoryContract):
    data: StockReceiptResult


class StockAdjustmentResult(_InventoryContract):
    """Committed inventory correction snapshot (durable retry response)."""

    batch: InventoryBatchRead
    movement: InventoryMovementRead
    replayed: bool = False


class StockAdjustmentResponse(_InventoryContract):
    data: StockAdjustmentResult


class BatchStatusChangeResult(_InventoryContract):
    """Staff-only batch status result; identical requests are no-ops."""

    batch: InventoryBatchRead
    changed: bool


class BatchStatusChangeResponse(_InventoryContract):
    data: BatchStatusChangeResult


class InventoryBatchResponse(BaseModel):
    data: InventoryBatchRead


class InventoryBatchPage(BaseModel):
    data: list[InventoryBatchRead]
    pagination: PaginationMeta


class InventoryAvailabilityResponse(BaseModel):
    data: InventoryAvailabilityRead


class InventoryMovementPage(BaseModel):
    data: list[InventoryMovementRead]
    pagination: PaginationMeta


class InventoryAlertRead(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['low_stock', 'expiring', 'expired', 'quarantined']
    variant_id: int
    batch_id: int | None
    quantity: Decimal
    expiry_date: date | None
    reorder_level: Decimal | None


class InventoryAlertPage(BaseModel):
    data: list[InventoryAlertRead]
    pagination: PaginationMeta


class InventoryReconciliationRead(BaseModel):
    batch_id: int
    variant_id: int
    status: str
    expiry_date: date | None
    remaining_quantity: Decimal
    last_quantity_after: Decimal | None
    reserved_quantity: Decimal
    stale_reserved_quantity: Decimal
    issues: list[Literal['missing_ledger', 'ledger_balance_mismatch', 'over_reserved',
                         'closed_with_stock', 'available_but_expired',
                         'stale_reservation']]


class InventoryReconciliationPage(BaseModel):
    data: list[InventoryReconciliationRead]
    pagination: PaginationMeta
