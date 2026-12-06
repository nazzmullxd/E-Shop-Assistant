"""Authenticated customer saved-address endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status

from app.api.v1.http_helpers import private_response, pagination_meta
from app.dependencies.authorization import require_permissions
from app.dependencies.services import get_customer_address_service
from app.schemas.delivery import (
    CustomerAddressDetailResponse,
    CustomerAddressListResponse,
    CustomerAddressPagination,
    CustomerAddressRead,
    CustomerAddressCreateRequest,
    CustomerAddressUpdateRequest,
    CustomerAddressServiceabilityCheckRequest,
    CustomerAddressServiceabilityRead,
    CustomerAddressServiceabilityResponse,
    DeliveryZonePublicRead,
)
from app.security.permissions import Permission
from app.services.customer_addresses import CustomerAddressService
from app.services.sessions import AuthenticatedPrincipal

router = APIRouter(prefix="/customers/me/addresses")
_CustomerAddressPrincipal = Annotated[
    AuthenticatedPrincipal,
    Depends(require_permissions(Permission.CUSTOMER_ADDRESSES_MANAGE_OWN)),
]


@router.get(
    "",
    response_model=CustomerAddressListResponse,
    summary="List the authenticated customer's saved addresses",
    description=(
        "Returns only addresses owned by the authenticated active customer. The customer "
        "identifier is derived from the persisted authentication session; callers cannot "
        "select another account. The default address is returned first, followed by the "
        "most recently created addresses. Optional is_default filtering and page-based "
        "pagination are supported."
    ),
)
def list_my_addresses(
    principal: _CustomerAddressPrincipal,
    service: Annotated[CustomerAddressService, Depends(get_customer_address_service)],
    response: Response,
    page: Annotated[int, Query(ge=1, le=100_000, description="One-based page number.")] = 1,
    page_size: Annotated[int, Query(ge=1, le=100, description="Maximum addresses per page.")] = 20,
    is_default: bool | None = Query(
        default=None, description="Optionally filter to default or non-default addresses."
    ),
) -> CustomerAddressListResponse:
    result = service.list_own_addresses(
        principal=principal,
        page=page,
        page_size=page_size,
        is_default=is_default,
    )
    private_response(response)
    return CustomerAddressListResponse(
        data=[CustomerAddressRead.model_validate(address) for address in result.items],
        pagination=pagination_meta(page, page_size, result.total, CustomerAddressPagination),
    )


def _serviceability_response(result) -> CustomerAddressServiceabilityResponse:
    zone = (
        DeliveryZonePublicRead(id=result.zone_id, code=result.zone_code, name=result.zone_name)
        if result.serviceable else None
    )
    return CustomerAddressServiceabilityResponse(
        data=CustomerAddressServiceabilityRead(
            serviceable=result.serviceable, reason=result.reason, delivery_zone=zone,
        )
    )


@router.post(
    "/serviceability",
    response_model=CustomerAddressServiceabilityResponse,
    summary="Check delivery coverage for a proposed city, area and postal code",
    description=(
        "Customer-only, read-only check against explicitly configured active coverage "
        "rules. Uncovered and ambiguous addresses return 200 with serviceable=false. "
        "This is not a reserved delivery slot or a binding checkout quote."
    ),
)
def check_draft_address_serviceability(
    payload: CustomerAddressServiceabilityCheckRequest,
    principal: _CustomerAddressPrincipal,
    service: Annotated[CustomerAddressService, Depends(get_customer_address_service)],
    response: Response,
) -> CustomerAddressServiceabilityResponse:
    result = service.check_draft_serviceability(principal=principal, payload=payload)
    private_response(response)
    return _serviceability_response(result)


@router.get(
    "/{address_id}/serviceability",
    response_model=CustomerAddressServiceabilityResponse,
    summary="Check current coverage for one owned saved address",
    description=(
        "Returns delivery-zone eligibility for an owned address. Foreign-owned and "
        "unknown address IDs both return 404. Delivery coverage is checked live "
        "and must be re-evaluated at checkout."
    ),
)
def check_saved_address_serviceability(
    address_id: Annotated[int, Path(gt=0)],
    principal: _CustomerAddressPrincipal,
    service: Annotated[CustomerAddressService, Depends(get_customer_address_service)],
    response: Response,
) -> CustomerAddressServiceabilityResponse:
    result = service.check_saved_address_serviceability(
        principal=principal, address_id=address_id,
    )
    private_response(response)
    return _serviceability_response(result)


@router.get(
    "/{address_id}",
    response_model=CustomerAddressDetailResponse,
    summary="Retrieve one of the authenticated customer's saved addresses",
    description=(
        "Returns an address only when it belongs to the authenticated active customer. "
        "An unknown address and an address owned by another customer both return 404."
    ),
)
def get_my_address(
    address_id: Annotated[int, Path(gt=0)],
    principal: _CustomerAddressPrincipal,
    service: Annotated[CustomerAddressService, Depends(get_customer_address_service)],
    response: Response,
) -> CustomerAddressDetailResponse:
    address = service.get_own_address(principal=principal, address_id=address_id)
    private_response(response)
    return CustomerAddressDetailResponse(data=CustomerAddressRead.model_validate(address))


@router.post(
    "",
    response_model=CustomerAddressDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an address for the authenticated customer",
    description=(
        "The first saved address automatically becomes the default. Optionally set "
        "is_default=true on creation to replace the current default. All changes "
        "are atomic and use a customer row lock; user_id is never accepted."
    ),
)
def create_my_address(
    payload: CustomerAddressCreateRequest,
    principal: _CustomerAddressPrincipal,
    service: Annotated[CustomerAddressService, Depends(get_customer_address_service)],
    response: Response,
) -> CustomerAddressDetailResponse:
    address = service.create_own_address(principal=principal, payload=payload)
    private_response(response)
    response.headers["Location"] = f"/api/v1/customers/me/addresses/{address.id}"
    return CustomerAddressDetailResponse(data=CustomerAddressRead.model_validate(address))


@router.patch(
    "/{address_id}",
    response_model=CustomerAddressDetailResponse,
    summary="Update an address owned by the authenticated customer",
    description=(
        "Partially update recipient/contact/location fields of an owned saved address. "
        "Default-address selection is available through the dedicated PUT operation. "
        "Unknown and other-customer addresses return the same 404."
    ),
)
def update_my_address(
    address_id: Annotated[int, Path(gt=0)],
    payload: CustomerAddressUpdateRequest,
    principal: _CustomerAddressPrincipal,
    service: Annotated[CustomerAddressService, Depends(get_customer_address_service)],
    response: Response,
) -> CustomerAddressDetailResponse:
    address = service.update_own_address(
        principal=principal, address_id=address_id, payload=payload
    )
    private_response(response)
    return CustomerAddressDetailResponse(data=CustomerAddressRead.model_validate(address))


@router.delete(
    "/{address_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an address owned by the authenticated customer",
    description=(
        "Deletes an owned address. If it was the default, the most recently "
        "created remaining address becomes the new default (ID breaks ties). "
        "Deleting the last address leaves no default. Foreign-owned and "
        "unknown IDs produce the same 404; the operation is transactional."
    ),
)
def delete_my_address(
    address_id: Annotated[int, Path(gt=0)],
    principal: _CustomerAddressPrincipal,
    service: Annotated[CustomerAddressService, Depends(get_customer_address_service)],
    response: Response,
) -> None:
    service.delete_own_address(principal=principal, address_id=address_id)
    private_response(response)


@router.put(
    "/{address_id}/default",
    response_model=CustomerAddressDetailResponse,
    summary="Select an owned saved address as the default",
    description=(
        "Atomically clears the previous default and selects an address belonging "
        "to the authenticated customer. Repeating the operation on the current "
        "default has no side effects. Other-customer and unknown IDs return 404."
    ),
)
def select_my_default_address(
    address_id: Annotated[int, Path(gt=0)],
    principal: _CustomerAddressPrincipal,
    service: Annotated[CustomerAddressService, Depends(get_customer_address_service)],
    response: Response,
) -> CustomerAddressDetailResponse:
    address = service.select_own_default_address(
        principal=principal, address_id=address_id
    )
    private_response(response)
    return CustomerAddressDetailResponse(data=CustomerAddressRead.model_validate(address))
