"""MVP-01 customer-owned cart HTTP endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response

from app.api.v1.http_helpers import private_response
from app.dependencies.authorization import require_permissions
from app.dependencies.services import get_customer_cart_service
from app.schemas.cart_coupon_contracts import CartItemUpsertRequest, CartQuoteRead, CartRead
from app.schemas.delivery import CustomerCartDeliveryQuoteRead
from app.security.permissions import Permission
from app.services.customer_cart import CustomerCartService
from app.services.sessions import AuthenticatedPrincipal

router = APIRouter(prefix="/customers/me/cart")
_Principal = Annotated[AuthenticatedPrincipal, Depends(require_permissions(Permission.CUSTOMER_CART_MANAGE_OWN))]
_Service = Annotated[CustomerCartService, Depends(get_customer_cart_service)]


@router.get("", response_model=CartRead)
def get_my_cart(principal: _Principal, service: _Service, response: Response) -> CartRead:
    result = service.get_cart(principal=principal)
    private_response(response)
    return result


@router.get("/quote", response_model=CartQuoteRead)
def get_my_cart_quote(principal: _Principal, service: _Service, response: Response) -> CartQuoteRead:
    result = service.get_quote(principal=principal)
    private_response(response)
    return result


@router.get("/delivery-quote", response_model=CustomerCartDeliveryQuoteRead)
def get_my_cart_delivery_quote(
    address_id: Annotated[int, Query(gt=0)],
    principal: _Principal, service: _Service, response: Response,
) -> CustomerCartDeliveryQuoteRead:
    result = service.get_delivery_quote(principal=principal, address_id=address_id)
    private_response(response)
    return result


@router.put("/items/{variant_id}", response_model=CartRead)
def upsert_my_cart_item(
    variant_id: Annotated[int, Path(gt=0)], payload: CartItemUpsertRequest,
    principal: _Principal, service: _Service, response: Response,
) -> CartRead:
    result = service.set_item(principal=principal, variant_id=variant_id, payload=payload)
    private_response(response)
    return result


@router.delete("/items/{variant_id}", response_model=CartRead)
def delete_my_cart_item(
    variant_id: Annotated[int, Path(gt=0)], principal: _Principal,
    service: _Service, response: Response,
) -> CartRead:
    result = service.delete_item(principal=principal, variant_id=variant_id)
    private_response(response)
    return result


@router.delete("/items", response_model=CartRead)
def clear_my_cart(principal: _Principal, service: _Service, response: Response) -> CartRead:
    result = service.clear_cart(principal=principal)
    private_response(response)
    return result
