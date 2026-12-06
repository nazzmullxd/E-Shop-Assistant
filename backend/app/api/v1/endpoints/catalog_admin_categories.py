"""Authenticated administrative category management (Phase 8 Part 2)."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status

from app.api.v1.http_helpers import direct_peer_ip, pagination_meta, private_response
from app.dependencies.authorization import require_any_permission, require_permissions
from app.dependencies.services import get_category_administration_service
from app.schemas.catalog_admin import (
    CategoryAdminListResponse,
    CategoryAdminRead,
    CategoryAdminResponse,
    CategoryCreateRequest,
    CategoryUpdateRequest,
)
from app.security.permissions import Permission
from app.services.catalog_admin import CategoryAdministrationService
from app.services.sessions import AuthenticatedPrincipal

router = APIRouter(prefix="/admin/catalog/categories")
_ReadPrincipal = Annotated[AuthenticatedPrincipal, Depends(require_any_permission(
    Permission.CATALOG_PRODUCTS_READ, Permission.CATALOG_CATEGORIES_MANAGE,
))]
_WritePrincipal = Annotated[AuthenticatedPrincipal, Depends(require_permissions(
    Permission.CATALOG_CATEGORIES_MANAGE,
))]
_CategoryService = Annotated[CategoryAdministrationService, Depends(get_category_administration_service)]


@router.get("", response_model=CategoryAdminListResponse)
def list_admin_categories(
    principal: _ReadPrincipal, service: _CategoryService, response: Response,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    q: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    is_active: bool | None = None,
    parent_id: Annotated[int | None, Query(gt=0)] = None,
    sort_by: Literal["sort_order", "name", "newest"] = "sort_order",
) -> CategoryAdminListResponse:
    result = service.list_categories(
        principal=principal, page=page, page_size=page_size, search=q,
        is_active=is_active, parent_id=parent_id, sort_by=sort_by,
    )
    private_response(response)
    return CategoryAdminListResponse(
        data=[CategoryAdminRead.model_validate(x) for x in result.items],
        pagination=pagination_meta(result.page, result.page_size, result.total),
    )


@router.get("/{category_id}", response_model=CategoryAdminResponse)
def get_admin_category(
    category_id: Annotated[int, Path(gt=0)],
    principal: _ReadPrincipal, service: _CategoryService, response: Response,
) -> CategoryAdminResponse:
    category = service.get_category(principal=principal, category_id=category_id)
    private_response(response)
    return CategoryAdminResponse(data=CategoryAdminRead.model_validate(category))


@router.post("", response_model=CategoryAdminResponse, status_code=status.HTTP_201_CREATED)
def create_admin_category(
    payload: CategoryCreateRequest, principal: _WritePrincipal,
    service: _CategoryService, response: Response, request: Request,
) -> CategoryAdminResponse:
    category = service.create_category(principal=principal, payload=payload, ip_address=direct_peer_ip(request))
    private_response(response)
    return CategoryAdminResponse(data=CategoryAdminRead.model_validate(category))


@router.patch("/{category_id}", response_model=CategoryAdminResponse)
def update_admin_category(
    category_id: Annotated[int, Path(gt=0)], payload: CategoryUpdateRequest,
    principal: _WritePrincipal, service: _CategoryService, response: Response,
    request: Request,
) -> CategoryAdminResponse:
    category = service.update_category(
        principal=principal, category_id=category_id, payload=payload, ip_address=direct_peer_ip(request),
    )
    private_response(response)
    return CategoryAdminResponse(data=CategoryAdminRead.model_validate(category))
