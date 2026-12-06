"""Phase 8.4: authenticated, product-scoped variant administration."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request, Response, status
from pydantic import BaseModel

from app.api.v1.http_helpers import direct_peer_ip, private_response
from app.dependencies.authorization import require_permissions
from app.dependencies.services import get_variant_administration_service
from app.schemas.catalog_admin import (
    ProductAdminVariant,
    VariantCreateRequest,
    VariantUpdateRequest,
)
from app.security.permissions import Permission
from app.services.catalog_admin_media import VariantAdministrationService
from app.services.sessions import AuthenticatedPrincipal

router = APIRouter(prefix="/admin/catalog/products/{product_id}/variants")
_ReadPrincipal = Annotated[AuthenticatedPrincipal, Depends(require_permissions(Permission.CATALOG_PRODUCTS_READ))]
_WritePrincipal = Annotated[AuthenticatedPrincipal, Depends(require_permissions(Permission.CATALOG_VARIANTS_MANAGE))]
_Service = Annotated[VariantAdministrationService, Depends(get_variant_administration_service)]
_ProductId = Annotated[int, Path(gt=0)]
_VariantId = Annotated[int, Path(gt=0)]


class VariantResponse(BaseModel):
    data: ProductAdminVariant


class VariantListResponse(BaseModel):
    data: list[ProductAdminVariant]


@router.get("", response_model=VariantListResponse)
def list_variants(product_id: _ProductId, principal: _ReadPrincipal,
                  service: _Service, response: Response) -> VariantListResponse:
    items = service.list_variants(principal=principal, product_id=product_id)
    private_response(response)
    return VariantListResponse(data=[ProductAdminVariant.model_validate(v) for v in items])


@router.get("/{variant_id}", response_model=VariantResponse)
def get_variant(product_id: _ProductId, variant_id: _VariantId,
                principal: _ReadPrincipal, service: _Service,
                response: Response) -> VariantResponse:
    item = service.get_variant(principal=principal, product_id=product_id, variant_id=variant_id)
    private_response(response)
    return VariantResponse(data=ProductAdminVariant.model_validate(item))


@router.post("", response_model=VariantResponse, status_code=status.HTTP_201_CREATED)
def create_variant(product_id: _ProductId, payload: VariantCreateRequest,
                   principal: _WritePrincipal, service: _Service,
                   response: Response, request: Request) -> VariantResponse:
    item = service.create_variant(principal=principal, product_id=product_id,
                                  payload=payload, ip_address=direct_peer_ip(request))
    private_response(response)
    return VariantResponse(data=ProductAdminVariant.model_validate(item))


@router.patch("/{variant_id}", response_model=VariantResponse)
def update_variant(product_id: _ProductId, variant_id: _VariantId,
                   payload: VariantUpdateRequest, principal: _WritePrincipal,
                   service: _Service, response: Response, request: Request) -> VariantResponse:
    item = service.update_variant(principal=principal, product_id=product_id,
                                  variant_id=variant_id, payload=payload,
                                  ip_address=direct_peer_ip(request))
    private_response(response)
    return VariantResponse(data=ProductAdminVariant.model_validate(item))
