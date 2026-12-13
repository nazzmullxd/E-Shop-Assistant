"""Staff-only stock receipts, corrections and inventory reporting endpoints."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response, status

from app.api.http import (
    direct_peer_ip,
    idempotent_write_response,
    pagination_meta,
    private_response,
)
from app.dependencies import (
    get_inventory_reporting_service,
    get_inventory_write_service,
    require_permissions,
)
from app.schemas.inventory_contracts import (
    BatchStatusChangeRequest,
    BatchStatusChangeResponse,
    InventoryAlertPage,
    InventoryAlertRead,
    InventoryAvailabilityRead,
    InventoryAvailabilityResponse,
    InventoryBatchPage,
    InventoryBatchRead,
    InventoryBatchResponse,
    InventoryMovementPage,
    InventoryMovementRead,
    InventoryReconciliationPage,
    InventoryReconciliationRead,
    StockAdjustmentRequest,
    StockAdjustmentResponse,
    StockReceiptRequest,
    StockReceiptResponse,
)
from app.security.permissions import Permission
from app.services.inventory_reporting import InventoryReportingService
from app.services.inventory_writes import InventoryWriteService
from app.services.sessions import AuthenticatedPrincipal

router = APIRouter(prefix="/admin/inventory", tags=["Inventory Administration"])
_Read = Annotated[AuthenticatedPrincipal, Depends(require_permissions(Permission.INVENTORY_READ))]
_Ledger = Annotated[
    AuthenticatedPrincipal, Depends(require_permissions(Permission.INVENTORY_LEDGER_READ))
]
_ReportingService = Annotated[InventoryReportingService, Depends(get_inventory_reporting_service)]
_Positive = Annotated[int, Path(gt=0)]
_Page = Annotated[int, Query(ge=1, le=100_000)]
_PerPage = Annotated[int, Query(ge=1, le=100)]

_BatchManage = Annotated[
    AuthenticatedPrincipal, Depends(require_permissions(Permission.INVENTORY_BATCHES_MANAGE))
]
_AdjustPrincipal = Annotated[
    AuthenticatedPrincipal, Depends(require_permissions(Permission.INVENTORY_ADJUST))
]
_ReceivingService = Annotated[InventoryWriteService, Depends(get_inventory_write_service)]
_AdjustmentService = Annotated[InventoryWriteService, Depends(get_inventory_write_service)]


@router.post(
    "/variants/{variant_id}/batches",
    response_model=StockReceiptResponse,
    status_code=status.HTTP_201_CREATED,
)
def receive_stock(
    variant_id: _Positive,
    payload: StockReceiptRequest,
    principal: _BatchManage,
    service: _ReceivingService,
    request: Request,
    response: Response,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> StockReceiptResponse:
    ip = direct_peer_ip(request)
    receipt = service.receive(
        principal=principal,
        variant_id=variant_id,
        payload=payload,
        idempotency_key=idempotency_key,
        ip_address=ip,
    )
    idempotent_write_response(response, receipt.replayed)
    return StockReceiptResponse(data=receipt)


@router.post(
    "/batches/{batch_id}/adjustments",
    response_model=StockAdjustmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def adjust_stock(
    batch_id: _Positive,
    payload: StockAdjustmentRequest,
    principal: _AdjustPrincipal,
    service: _AdjustmentService,
    request: Request,
    response: Response,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> StockAdjustmentResponse:
    result = service.adjust(
        principal=principal,
        batch_id=batch_id,
        payload=payload,
        idempotency_key=idempotency_key,
        ip_address=direct_peer_ip(request),
    )
    idempotent_write_response(response, result.replayed)
    return StockAdjustmentResponse(data=result)


@router.patch("/batches/{batch_id}/status", response_model=BatchStatusChangeResponse)
def change_batch_status(
    batch_id: _Positive,
    payload: BatchStatusChangeRequest,
    principal: _BatchManage,
    service: _AdjustmentService,
    request: Request,
    response: Response,
) -> BatchStatusChangeResponse:
    result = service.change_status(
        principal=principal, batch_id=batch_id, payload=payload, ip_address=direct_peer_ip(request)
    )
    private_response(response)
    return BatchStatusChangeResponse(data=result)


@router.get("/variants/{variant_id}/availability", response_model=InventoryAvailabilityResponse)
def get_availability(
    variant_id: _Positive, principal: _Read, service: _ReportingService, response: Response
) -> InventoryAvailabilityResponse:
    value = service.availability(principal, variant_id)
    private_response(response)
    return InventoryAvailabilityResponse(data=InventoryAvailabilityRead.model_validate(value))


@router.get("/variants/{variant_id}/batches", response_model=InventoryBatchPage)
def list_batches(
    variant_id: _Positive,
    principal: _Read,
    service: _ReportingService,
    response: Response,
    page: _Page = 1,
    per_page: _PerPage = 20,
    status: Literal["available", "quarantined", "expired", "closed"] | None = None,
    expiring_before: date | None = None,
) -> InventoryBatchPage:
    rows, total = service.batches(
        principal,
        variant_id,
        page=page,
        per_page=per_page,
        status=status,
        expiring_before=expiring_before,
    )
    private_response(response)
    return InventoryBatchPage(
        data=[InventoryBatchRead.model_validate(x) for x in rows],
        pagination=pagination_meta(page, per_page, total),
    )


@router.get("/batches/{batch_id}", response_model=InventoryBatchResponse)
def get_batch(
    batch_id: _Positive, principal: _Read, service: _ReportingService, response: Response
) -> InventoryBatchResponse:
    row = service.batch(principal, batch_id)
    private_response(response)
    return InventoryBatchResponse(data=InventoryBatchRead.model_validate(row))


@router.get("/movements", response_model=InventoryMovementPage)
def list_movements(
    principal: _Ledger,
    service: _ReportingService,
    response: Response,
    page: _Page = 1,
    per_page: _PerPage = 20,
    variant_id: Annotated[int | None, Query(gt=0)] = None,
    batch_id: Annotated[int | None, Query(gt=0)] = None,
    from_date: date | None = None,
    to_date: date | None = None,
    movement_type: Literal[
        "opening_balance",
        "receipt",
        "sale",
        "adjustment_in",
        "adjustment_out",
        "cancellation_return",
        "return_received",
        "damage",
        "expiry_writeoff",
    ]
    | None = None,
) -> InventoryMovementPage:
    rows, total = service.movements(
        principal,
        page=page,
        per_page=per_page,
        variant_id=variant_id,
        batch_id=batch_id,
        from_date=from_date,
        to_date=to_date,
        movement_type=movement_type,
    )
    private_response(response)
    return InventoryMovementPage(
        data=[InventoryMovementRead.model_validate(x) for x in rows],
        pagination=pagination_meta(page, per_page, total),
    )


@router.get("/alerts", response_model=InventoryAlertPage)
def list_alerts(
    principal: _Read,
    service: _ReportingService,
    response: Response,
    page: _Page = 1,
    per_page: _PerPage = 20,
    days_ahead: Annotated[int, Query(ge=0, le=365)] = 30,
    kind: Literal["low_stock", "expiring", "expired", "quarantined"] | None = None,
    variant_id: Annotated[int | None, Query(gt=0)] = None,
) -> InventoryAlertPage:
    rows, total = service.alerts(
        principal,
        page=page,
        per_page=per_page,
        days_ahead=days_ahead,
        kind=kind,
        variant_id=variant_id,
    )
    private_response(response)
    return InventoryAlertPage(
        data=[InventoryAlertRead.model_validate(x) for x in rows],
        pagination=pagination_meta(page, per_page, total),
    )


@router.get("/reconciliation", response_model=InventoryReconciliationPage)
def reconciliation(
    principal: _Ledger,
    service: _ReportingService,
    response: Response,
    page: _Page = 1,
    per_page: _PerPage = 20,
    variant_id: Annotated[int | None, Query(gt=0)] = None,
) -> InventoryReconciliationPage:
    rows, total = service.reconciliation(
        principal, page=page, per_page=per_page, variant_id=variant_id
    )
    private_response(response)
    return InventoryReconciliationPage(
        data=[InventoryReconciliationRead.model_validate(x) for x in rows],
        pagination=pagination_meta(page, per_page, total),
    )
