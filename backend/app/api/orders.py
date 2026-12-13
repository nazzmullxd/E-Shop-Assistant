"""Customer orders, COD checkout and manager order and delivery endpoints."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Path, Query, Response, status

from app.api.http import idempotent_write_response, pagination_meta, private_response
from app.dependencies import (
    get_cod_checkout_service,
    get_customer_order_service,
    get_delivery_configuration_service,
    get_order_management_service,
    require_permissions,
)
from app.schemas.delivery import (
    DeliveryQueueItemRead,
    DeliveryQueueResponse,
    DeliveryZoneAdminListResponse,
    DeliveryZoneAdminRead,
    DeliveryZoneAdminResponse,
    DeliveryZonePriceUpdateRequest,
    ManagerDeliveryStatusUpdateRequest,
    OrderTrackingEventRead,
    OrderTrackingRead,
    OrderTrackingResponse,
)
from app.schemas.orders import (
    AdminOrderDetailRead,
    AdminOrderPageResponse,
    AdminOrderResponse,
    AdminOrderSummaryRead,
    CODCheckoutRequest,
    CODCheckoutResponse,
    CustomerOrderDetailRead,
    CustomerOrderResponse,
    ManagerOrderCancelRequest,
    ManagerOrderStatusUpdateRequest,
    OrderPageResponse,
    OrderSummaryRead,
)
from app.security.permissions import Permission
from app.services.checkout import CODCheckoutService
from app.services.delivery_serviceability import DeliveryConfigurationService
from app.services.order_management import CustomerOrderService, OrderManagementService
from app.services.sessions import AuthenticatedPrincipal

customer_router = APIRouter(prefix="/customers/me/orders")
admin_router = APIRouter(prefix="/admin/orders")

_CustomerRead = Annotated[
    AuthenticatedPrincipal,
    Depends(require_permissions(Permission.CUSTOMER_ORDERS_READ_OWN)),
]
_CustomerCancel = Annotated[
    AuthenticatedPrincipal,
    Depends(require_permissions(Permission.CUSTOMER_ORDERS_CANCEL_OWN)),
]
_ManagerRead = Annotated[
    AuthenticatedPrincipal,
    Depends(require_permissions(Permission.ORDERS_READ)),
]
_ManagerFulfill = Annotated[
    AuthenticatedPrincipal,
    Depends(require_permissions(Permission.ORDERS_FULFILL)),
]
_ManagerCancel = Annotated[
    AuthenticatedPrincipal,
    Depends(require_permissions(Permission.ORDERS_CANCEL)),
]
_CustomerOrders = Annotated[CustomerOrderService, Depends(get_customer_order_service)]
_OrderManagement = Annotated[OrderManagementService, Depends(get_order_management_service)]
_OrderId = Annotated[int, Path(gt=0)]


@customer_router.get("", response_model=OrderPageResponse)
def list_my_orders(
    principal: _CustomerRead,
    service: _CustomerOrders,
    response: Response,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> OrderPageResponse:
    rows = service.list_orders(
        customer_id=principal.user.id,
        limit=page_size,
        offset=(page - 1) * page_size,
    )
    total = service.count_orders(customer_id=principal.user.id)
    private_response(response)
    return OrderPageResponse(
        data=[OrderSummaryRead.model_validate(row) for row in rows],
        pagination=pagination_meta(page, page_size, total),
    )


@customer_router.get("/{order_id}", response_model=CustomerOrderResponse)
def get_my_order(
    order_id: _OrderId,
    principal: _CustomerRead,
    service: _CustomerOrders,
    response: Response,
) -> CustomerOrderResponse:
    order = service.get_order(order_id=order_id, customer_id=principal.user.id)
    private_response(response)
    return CustomerOrderResponse(data=CustomerOrderDetailRead.model_validate(order))


@customer_router.get("/{order_id}/tracking", response_model=OrderTrackingResponse)
def get_my_order_tracking(
    order_id: _OrderId,
    principal: _CustomerRead,
    service: _CustomerOrders,
    response: Response,
) -> OrderTrackingResponse:
    """Return a compact delivery timeline for an order owned by this customer."""
    order = service.get_order(order_id=order_id, customer_id=principal.user.id)
    history = sorted(
        order.status_history,
        key=lambda event: (event.created_at, event.id or 0),
    )
    private_response(response)
    return OrderTrackingResponse(
        data=OrderTrackingRead(
            order_id=order.id,
            order_number=order.order_number,
            status=order.status,
            payment_method=order.payment_method,
            payment_status=order.payment_status,
            delivery_fee=order.delivery_fee,
            total_amount=order.total_amount,
            currency=order.currency,
            placed_at=order.created_at,
            last_updated_at=order.updated_at,
            events=[
                OrderTrackingEventRead(
                    previous_status=event.old_status,
                    status=event.new_status,
                    note=event.note,
                    occurred_at=event.created_at,
                )
                for event in history
            ],
        )
    )


@customer_router.post("/{order_id}/cancel", response_model=CustomerOrderResponse)
def cancel_my_order(
    order_id: _OrderId,
    principal: _CustomerCancel,
    service: _OrderManagement,
    response: Response,
) -> CustomerOrderResponse:
    result = service.cancel_customer_order(principal=principal, order_id=order_id)
    private_response(response)
    return CustomerOrderResponse(
        data=CustomerOrderDetailRead.model_validate(result.order),
        message=result.message,
    )


@admin_router.get("", response_model=AdminOrderPageResponse)
def list_admin_orders(
    principal: _ManagerRead,
    service: _OrderManagement,
    response: Response,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    status: Literal[
        "pending",
        "confirmed",
        "processing",
        "packed",
        "out_for_delivery",
        "delivered",
        "cancelled",
        "failed_delivery",
    ]
    | None = None,
) -> AdminOrderPageResponse:
    rows, total = service.list_manager_orders(
        principal=principal,
        limit=page_size,
        offset=(page - 1) * page_size,
        status=status,
    )
    private_response(response)
    return AdminOrderPageResponse(
        data=[AdminOrderSummaryRead.model_validate(row) for row in rows],
        pagination=pagination_meta(page, page_size, total),
    )


@admin_router.get("/{order_id}", response_model=AdminOrderResponse)
def get_admin_order(
    order_id: _OrderId,
    principal: _ManagerRead,
    service: _OrderManagement,
    response: Response,
) -> AdminOrderResponse:
    order = service.get_manager_order(principal=principal, order_id=order_id)
    private_response(response)
    return AdminOrderResponse(data=AdminOrderDetailRead.model_validate(order))


@admin_router.patch("/{order_id}/status", response_model=AdminOrderResponse)
def update_admin_order_status(
    order_id: _OrderId,
    payload: ManagerOrderStatusUpdateRequest,
    principal: _ManagerFulfill,
    service: _OrderManagement,
    response: Response,
) -> AdminOrderResponse:
    result = service.transition_manager_order(
        principal=principal,
        order_id=order_id,
        target_status=payload.status,
        note=payload.note,
        cod_cash_collected=payload.cod_cash_collected,
    )
    private_response(response)
    return AdminOrderResponse(
        data=AdminOrderDetailRead.model_validate(result.order),
        message=result.message,
    )


@admin_router.post("/{order_id}/cancel", response_model=AdminOrderResponse)
def cancel_admin_order(
    order_id: _OrderId,
    payload: ManagerOrderCancelRequest,
    principal: _ManagerCancel,
    service: _OrderManagement,
    response: Response,
) -> AdminOrderResponse:
    result = service.cancel_manager_order(
        principal=principal,
        order_id=order_id,
        reason=payload.reason,
    )
    private_response(response)
    return AdminOrderResponse(
        data=AdminOrderDetailRead.model_validate(result.order),
        message=result.message,
    )


checkout_router = APIRouter(prefix="/customers/me")
_CheckoutPrincipal = Annotated[
    AuthenticatedPrincipal, Depends(require_permissions(Permission.CUSTOMER_CART_MANAGE_OWN))
]
_CheckoutService = Annotated[CODCheckoutService, Depends(get_cod_checkout_service)]


@checkout_router.post(
    "/checkout", response_model=CODCheckoutResponse, status_code=status.HTTP_201_CREATED
)
def checkout_cod(
    payload: CODCheckoutRequest,
    principal: _CheckoutPrincipal,
    service: _CheckoutService,
    response: Response,
    idempotency_key: Annotated[
        str, Header(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,127}$")
    ],
) -> CODCheckoutResponse:
    result = service.place_order(
        principal=principal, payload=payload, idempotency_key=idempotency_key
    )
    idempotent_write_response(response, result.replayed)
    return result


delivery_router = APIRouter(prefix="/admin/delivery")
_DeliveryPrincipal = Annotated[
    AuthenticatedPrincipal, Depends(require_permissions(Permission.DELIVERY_MANAGE))
]
_Configuration = Annotated[
    DeliveryConfigurationService, Depends(get_delivery_configuration_service)
]
_ZoneId = Annotated[int, Path(gt=0)]


def _zone_read(zone, coverage_count: int) -> DeliveryZoneAdminRead:
    return DeliveryZoneAdminRead.model_validate(
        {
            "id": zone.id,
            "name": zone.name,
            "code": zone.code,
            "description": zone.description,
            "delivery_fee": zone.delivery_fee,
            "free_delivery_threshold": zone.free_delivery_threshold,
            "minimum_order_amount": zone.minimum_order_amount,
            "is_active": zone.is_active,
            "active_coverage_count": coverage_count,
        }
    )


@delivery_router.get("/zones", response_model=DeliveryZoneAdminListResponse)
def list_delivery_zones(
    principal: _DeliveryPrincipal,
    service: _Configuration,
    response: Response,
) -> DeliveryZoneAdminListResponse:
    rows = service.list_zones(principal=principal)
    private_response(response)
    return DeliveryZoneAdminListResponse(data=[_zone_read(zone, count) for zone, count in rows])


@delivery_router.patch("/zones/{zone_id}", response_model=DeliveryZoneAdminResponse)
def update_delivery_zone(
    zone_id: _ZoneId,
    payload: DeliveryZonePriceUpdateRequest,
    principal: _DeliveryPrincipal,
    service: _Configuration,
    response: Response,
) -> DeliveryZoneAdminResponse:
    zone, coverage_count = service.update_zone(
        principal=principal,
        zone_id=zone_id,
        changes=payload.model_dump(exclude_unset=True),
    )
    private_response(response)
    return DeliveryZoneAdminResponse(
        data=_zone_read(zone, coverage_count),
        message=(
            "Delivery-zone pricing updated. Existing orders retain their checkout fee snapshot."
        ),
    )


@delivery_router.get("/orders", response_model=DeliveryQueueResponse)
def list_delivery_queue(
    principal: _DeliveryPrincipal,
    service: _OrderManagement,
    response: Response,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> DeliveryQueueResponse:
    rows, total = service.list_delivery_queue(
        principal=principal,
        limit=page_size,
        offset=(page - 1) * page_size,
    )
    private_response(response)
    return DeliveryQueueResponse(
        data=[DeliveryQueueItemRead.model_validate(row) for row in rows],
        pagination=pagination_meta(page, page_size, total),
    )


@delivery_router.patch("/orders/{order_id}/status", response_model=AdminOrderResponse)
def update_delivery_order_status(
    order_id: _OrderId,
    payload: ManagerDeliveryStatusUpdateRequest,
    principal: _DeliveryPrincipal,
    service: _OrderManagement,
    response: Response,
) -> AdminOrderResponse:
    result = service.transition_delivery_order(
        principal=principal,
        order_id=order_id,
        target_status=payload.status,
        note=payload.note,
        cod_cash_collected=payload.cod_cash_collected,
    )
    private_response(response)
    return AdminOrderResponse(
        data=AdminOrderDetailRead.model_validate(result.order),
        message=result.message,
    )
