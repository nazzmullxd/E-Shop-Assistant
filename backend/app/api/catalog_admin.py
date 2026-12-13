"""Authorized category, product and variant administration."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from pydantic import BaseModel

from app.api.http import direct_peer_ip, pagination_meta, private_response
from app.dependencies import (
    get_category_administration_service,
    get_product_administration_service,
    get_variant_administration_service,
    require_any_permission,
    require_permissions,
)
from app.schemas.catalog_admin import (
    CategoryAdminListResponse,
    CategoryAdminRead,
    CategoryAdminResponse,
    CategoryCreateRequest,
    CategoryUpdateRequest,
    ProductAdminListResponse,
    ProductAdminRead,
    ProductAdminResponse,
    ProductAdminVariant,
    ProductAvailabilityUpdateRequest,
    ProductCreateRequest,
    ProductUpdateRequest,
    VariantCreateRequest,
    VariantUpdateRequest,
)
from app.security.permissions import Permission
from app.services.catalog_admin import CategoryAdministrationService, ProductAdministrationService
from app.services.catalog_admin_media import VariantAdministrationService
from app.services.sessions import AuthenticatedPrincipal

categories_router = APIRouter(prefix="/admin/catalog/categories")


_CategoryReadPrincipal = Annotated[
    AuthenticatedPrincipal,
    Depends(
        require_any_permission(
            Permission.CATALOG_PRODUCTS_READ,
            Permission.CATALOG_CATEGORIES_MANAGE,
        )
    ),
]


_CategoryWritePrincipal = Annotated[
    AuthenticatedPrincipal,
    Depends(
        require_permissions(
            Permission.CATALOG_CATEGORIES_MANAGE,
        )
    ),
]


_CategoryCategoryService = Annotated[
    CategoryAdministrationService, Depends(get_category_administration_service)
]


@categories_router.get("", response_model=CategoryAdminListResponse)
def list_admin_categories(
    principal: _CategoryReadPrincipal,
    service: _CategoryCategoryService,
    response: Response,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    q: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    is_active: bool | None = None,
    parent_id: Annotated[int | None, Query(gt=0)] = None,
    sort_by: Literal["sort_order", "name", "newest"] = "sort_order",
) -> CategoryAdminListResponse:
    result = service.list_categories(
        principal=principal,
        page=page,
        page_size=page_size,
        search=q,
        is_active=is_active,
        parent_id=parent_id,
        sort_by=sort_by,
    )
    private_response(response)
    return CategoryAdminListResponse(
        data=[CategoryAdminRead.model_validate(x) for x in result.items],
        pagination=pagination_meta(result.page, result.page_size, result.total),
    )


@categories_router.get("/{category_id}", response_model=CategoryAdminResponse)
def get_admin_category(
    category_id: Annotated[int, Path(gt=0)],
    principal: _CategoryReadPrincipal,
    service: _CategoryCategoryService,
    response: Response,
) -> CategoryAdminResponse:
    category = service.get_category(principal=principal, category_id=category_id)
    private_response(response)
    return CategoryAdminResponse(data=CategoryAdminRead.model_validate(category))


@categories_router.post(
    "", response_model=CategoryAdminResponse, status_code=status.HTTP_201_CREATED
)
def create_admin_category(
    payload: CategoryCreateRequest,
    principal: _CategoryWritePrincipal,
    service: _CategoryCategoryService,
    response: Response,
    request: Request,
) -> CategoryAdminResponse:
    category = service.create_category(
        principal=principal, payload=payload, ip_address=direct_peer_ip(request)
    )
    private_response(response)
    return CategoryAdminResponse(data=CategoryAdminRead.model_validate(category))


@categories_router.patch("/{category_id}", response_model=CategoryAdminResponse)
def update_admin_category(
    category_id: Annotated[int, Path(gt=0)],
    payload: CategoryUpdateRequest,
    principal: _CategoryWritePrincipal,
    service: _CategoryCategoryService,
    response: Response,
    request: Request,
) -> CategoryAdminResponse:
    category = service.update_category(
        principal=principal,
        category_id=category_id,
        payload=payload,
        ip_address=direct_peer_ip(request),
    )
    private_response(response)
    return CategoryAdminResponse(data=CategoryAdminRead.model_validate(category))


products_router = APIRouter(prefix="/admin/catalog/products")


_ProductsReadPrincipal = Annotated[
    AuthenticatedPrincipal, Depends(require_permissions(Permission.CATALOG_PRODUCTS_READ))
]


_ProductsWritePrincipal = Annotated[
    AuthenticatedPrincipal, Depends(require_permissions(Permission.CATALOG_PRODUCTS_MANAGE))
]


_ProductsAvailabilityPrincipal = Annotated[
    AuthenticatedPrincipal,
    Depends(require_permissions(Permission.CATALOG_PRODUCTS_AVAILABILITY_MANAGE)),
]


_ProductsProductService = Annotated[
    ProductAdministrationService, Depends(get_product_administration_service)
]


@products_router.get("", response_model=ProductAdminListResponse)
def list_admin_products(
    principal: _ProductsReadPrincipal,
    service: _ProductsProductService,
    response: Response,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    q: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    category_id: Annotated[int | None, Query(gt=0)] = None,
    is_active: bool | None = None,
    is_featured: bool | None = None,
    sort_by: Literal["newest", "name", "created_oldest"] = "newest",
) -> ProductAdminListResponse:
    result = service.list_products(
        principal=principal,
        page=page,
        page_size=page_size,
        search=q,
        category_id=category_id,
        is_active=is_active,
        is_featured=is_featured,
        sort_by=sort_by,
    )
    private_response(response)
    return ProductAdminListResponse(
        data=[ProductAdminRead.model_validate(p) for p in result.items],
        pagination=pagination_meta(result.page, result.page_size, result.total),
    )


@products_router.get("/{product_id}", response_model=ProductAdminResponse)
def get_admin_product(
    product_id: Annotated[int, Path(gt=0)],
    principal: _ProductsReadPrincipal,
    service: _ProductsProductService,
    response: Response,
) -> ProductAdminResponse:
    item = service.get_product(principal=principal, product_id=product_id)
    private_response(response)
    return ProductAdminResponse(data=ProductAdminRead.model_validate(item))


@products_router.post("", response_model=ProductAdminResponse, status_code=status.HTTP_201_CREATED)
def create_admin_product(
    payload: ProductCreateRequest,
    principal: _ProductsWritePrincipal,
    service: _ProductsProductService,
    response: Response,
    request: Request,
) -> ProductAdminResponse:
    item = service.create_product(
        principal=principal, payload=payload, ip_address=direct_peer_ip(request)
    )
    private_response(response)
    return ProductAdminResponse(data=ProductAdminRead.model_validate(item))


@products_router.patch("/{product_id}", response_model=ProductAdminResponse)
def update_admin_product(
    product_id: Annotated[int, Path(gt=0)],
    payload: ProductUpdateRequest,
    principal: _ProductsWritePrincipal,
    service: _ProductsProductService,
    response: Response,
    request: Request,
) -> ProductAdminResponse:
    item = service.update_product(
        principal=principal,
        product_id=product_id,
        payload=payload,
        ip_address=direct_peer_ip(request),
    )
    private_response(response)
    return ProductAdminResponse(data=ProductAdminRead.model_validate(item))


@products_router.patch("/{product_id}/availability", response_model=ProductAdminResponse)
def update_admin_product_availability(
    product_id: Annotated[int, Path(gt=0)],
    payload: ProductAvailabilityUpdateRequest,
    principal: _ProductsAvailabilityPrincipal,
    service: _ProductsProductService,
    response: Response,
    request: Request,
) -> ProductAdminResponse:
    item = service.update_availability(
        principal=principal,
        product_id=product_id,
        payload=payload,
        ip_address=direct_peer_ip(request),
    )
    private_response(response)
    return ProductAdminResponse(data=ProductAdminRead.model_validate(item))


variants_router = APIRouter(prefix="/admin/catalog/products/{product_id}/variants")


_VariantsReadPrincipal = Annotated[
    AuthenticatedPrincipal, Depends(require_permissions(Permission.CATALOG_PRODUCTS_READ))
]


_VariantsWritePrincipal = Annotated[
    AuthenticatedPrincipal, Depends(require_permissions(Permission.CATALOG_VARIANTS_MANAGE))
]


_VariantsService = Annotated[
    VariantAdministrationService, Depends(get_variant_administration_service)
]


_VariantsProductId = Annotated[int, Path(gt=0)]


_VariantsVariantId = Annotated[int, Path(gt=0)]


class VariantResponse(BaseModel):
    data: ProductAdminVariant


class VariantListResponse(BaseModel):
    data: list[ProductAdminVariant]


@variants_router.get("", response_model=VariantListResponse)
def list_variants(
    product_id: _VariantsProductId,
    principal: _VariantsReadPrincipal,
    service: _VariantsService,
    response: Response,
) -> VariantListResponse:
    items = service.list_variants(principal=principal, product_id=product_id)
    private_response(response)
    return VariantListResponse(data=[ProductAdminVariant.model_validate(v) for v in items])


@variants_router.get("/{variant_id}", response_model=VariantResponse)
def get_variant(
    product_id: _VariantsProductId,
    variant_id: _VariantsVariantId,
    principal: _VariantsReadPrincipal,
    service: _VariantsService,
    response: Response,
) -> VariantResponse:
    item = service.get_variant(principal=principal, product_id=product_id, variant_id=variant_id)
    private_response(response)
    return VariantResponse(data=ProductAdminVariant.model_validate(item))


@variants_router.post("", response_model=VariantResponse, status_code=status.HTTP_201_CREATED)
def create_variant(
    product_id: _VariantsProductId,
    payload: VariantCreateRequest,
    principal: _VariantsWritePrincipal,
    service: _VariantsService,
    response: Response,
    request: Request,
) -> VariantResponse:
    item = service.create_variant(
        principal=principal,
        product_id=product_id,
        payload=payload,
        ip_address=direct_peer_ip(request),
    )
    private_response(response)
    return VariantResponse(data=ProductAdminVariant.model_validate(item))


@variants_router.patch("/{variant_id}", response_model=VariantResponse)
def update_variant(
    product_id: _VariantsProductId,
    variant_id: _VariantsVariantId,
    payload: VariantUpdateRequest,
    principal: _VariantsWritePrincipal,
    service: _VariantsService,
    response: Response,
    request: Request,
) -> VariantResponse:
    item = service.update_variant(
        principal=principal,
        product_id=product_id,
        variant_id=variant_id,
        payload=payload,
        ip_address=direct_peer_ip(request),
    )
    private_response(response)
    return VariantResponse(data=ProductAdminVariant.model_validate(item))
