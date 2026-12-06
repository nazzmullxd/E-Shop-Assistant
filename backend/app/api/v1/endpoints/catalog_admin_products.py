"""Phase 8 Part 3: authenticated product metadata and publication endpoints."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status

from app.api.v1.http_helpers import direct_peer_ip, pagination_meta, private_response
from app.dependencies.authorization import require_permissions
from app.dependencies.services import get_product_administration_service
from app.schemas.catalog_admin import (
    ProductAdminListResponse,
    ProductAdminRead,
    ProductAdminResponse,
    ProductAvailabilityUpdateRequest,
    ProductCreateRequest,
    ProductUpdateRequest,
)
from app.security.permissions import Permission
from app.services.catalog_admin import ProductAdministrationService
from app.services.sessions import AuthenticatedPrincipal

router = APIRouter(prefix="/admin/catalog/products")
_ReadPrincipal = Annotated[AuthenticatedPrincipal, Depends(require_permissions(Permission.CATALOG_PRODUCTS_READ))]
_WritePrincipal = Annotated[AuthenticatedPrincipal, Depends(require_permissions(Permission.CATALOG_PRODUCTS_MANAGE))]
_AvailabilityPrincipal = Annotated[AuthenticatedPrincipal, Depends(require_permissions(Permission.CATALOG_PRODUCTS_AVAILABILITY_MANAGE))]
_ProductService = Annotated[ProductAdministrationService, Depends(get_product_administration_service)]


@router.get("", response_model=ProductAdminListResponse)
def list_admin_products(
    principal: _ReadPrincipal, service: _ProductService, response: Response,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    q: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    category_id: Annotated[int | None, Query(gt=0)] = None,
    is_active: bool | None = None,
    is_featured: bool | None = None,
    sort_by: Literal["newest", "name", "created_oldest"] = "newest",
) -> ProductAdminListResponse:
    result = service.list_products(
        principal=principal, page=page, page_size=page_size, search=q,
        category_id=category_id, is_active=is_active, is_featured=is_featured, sort_by=sort_by,
    )
    private_response(response)
    return ProductAdminListResponse(
        data=[ProductAdminRead.model_validate(p) for p in result.items],
        pagination=pagination_meta(result.page, result.page_size, result.total),
    )


@router.get("/{product_id}", response_model=ProductAdminResponse)
def get_admin_product(
    product_id: Annotated[int, Path(gt=0)], principal: _ReadPrincipal,
    service: _ProductService, response: Response,
) -> ProductAdminResponse:
    item = service.get_product(principal=principal, product_id=product_id)
    private_response(response)
    return ProductAdminResponse(data=ProductAdminRead.model_validate(item))


@router.post("", response_model=ProductAdminResponse, status_code=status.HTTP_201_CREATED)
def create_admin_product(
    payload: ProductCreateRequest, principal: _WritePrincipal,
    service: _ProductService, response: Response, request: Request,
) -> ProductAdminResponse:
    item = service.create_product(principal=principal, payload=payload, ip_address=direct_peer_ip(request))
    private_response(response)
    return ProductAdminResponse(data=ProductAdminRead.model_validate(item))


@router.patch("/{product_id}", response_model=ProductAdminResponse)
def update_admin_product(
    product_id: Annotated[int, Path(gt=0)], payload: ProductUpdateRequest,
    principal: _WritePrincipal, service: _ProductService, response: Response,
    request: Request,
) -> ProductAdminResponse:
    item = service.update_product(
        principal=principal, product_id=product_id, payload=payload, ip_address=direct_peer_ip(request),
    )
    private_response(response)
    return ProductAdminResponse(data=ProductAdminRead.model_validate(item))


@router.patch("/{product_id}/availability", response_model=ProductAdminResponse)
def update_admin_product_availability(
    product_id: Annotated[int, Path(gt=0)], payload: ProductAvailabilityUpdateRequest,
    principal: _AvailabilityPrincipal, service: _ProductService, response: Response,
    request: Request,
) -> ProductAdminResponse:
    item = service.update_availability(
        principal=principal, product_id=product_id, payload=payload, ip_address=direct_peer_ip(request),
    )
    private_response(response)
    return ProductAdminResponse(data=ProductAdminRead.model_validate(item))
