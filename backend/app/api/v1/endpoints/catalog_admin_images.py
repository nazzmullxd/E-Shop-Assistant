"""Phase 8.5: authenticated media administration and gated image retrieval."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Path, Request, Response, UploadFile, status
from pydantic import BaseModel

from app.api.v1.http_helpers import direct_peer_ip, private_response
from app.core.exceptions import AppError
from app.dependencies.authorization import require_permissions
from app.dependencies.services import get_product_image_administration_service
from app.schemas.catalog_admin import ProductAdminImage, ProductImageMetadataUpdateRequest
from app.security.permissions import Permission
from app.services.catalog_admin_media import ProductImageAdministrationService
from app.services.media_storage import MAX_UPLOAD_BYTES, validate_image
from app.services.sessions import AuthenticatedPrincipal

router = APIRouter(prefix="/admin/catalog/products/{product_id}/images")
public_router = APIRouter(prefix="/media/product-images")
_ReadPrincipal = Annotated[AuthenticatedPrincipal, Depends(require_permissions(Permission.CATALOG_PRODUCTS_READ))]
_WritePrincipal = Annotated[AuthenticatedPrincipal, Depends(require_permissions(Permission.CATALOG_PRODUCTS_MANAGE))]
_Service = Annotated[ProductImageAdministrationService, Depends(get_product_image_administration_service)]
_ProductId = Annotated[int, Path(gt=0)]
_ImageId = Annotated[int, Path(gt=0)]


class ImageResponse(BaseModel):
    data: ProductAdminImage


class ImageListResponse(BaseModel):
    data: list[ProductAdminImage]


def _read(image, request: Request) -> ProductAdminImage:
    # Relative same-origin URL avoids untrusted Host-header URL construction.
    read = ProductAdminImage.model_validate(image)
    read.preview_url = (f"{request.app.state.settings.api_v1_prefix}/admin/catalog/products/"
                        f"{image.product_id}/images/{image.id}/content")
    return read


@router.get("", response_model=ImageListResponse)
def list_images(product_id: _ProductId, principal: _ReadPrincipal, service: _Service,
                response: Response, request: Request) -> ImageListResponse:
    images = service.list_images(principal=principal, product_id=product_id)
    private_response(response)
    return ImageListResponse(data=[_read(image, request) for image in images])


@router.post("", response_model=ImageResponse, status_code=status.HTTP_201_CREATED)
async def upload_image(product_id: _ProductId, principal: _WritePrincipal, service: _Service,
                       response: Response, request: Request,
                       file: Annotated[UploadFile, File()],
                       alt_text: Annotated[str | None, Form(max_length=255)] = None,
                       sort_order: Annotated[int, Form()] = 0,
                       is_primary: Annotated[bool, Form()] = False) -> ImageResponse:
    # Reject undeclared multipart fields, including supplied storage_key or path.
    form = await request.form()
    if any(key not in {"file", "alt_text", "sort_order", "is_primary"} for key in form.keys()) or len(form.getlist("file")) != 1:
        raise AppError(code="INVALID_IMAGE_UPLOAD", status_code=422,
                       message="Upload supports only file, alt_text, sort_order and is_primary.")
    try:
        chunks = bytearray()
        while len(chunks) <= MAX_UPLOAD_BYTES:
            fragment = await file.read(min(65536, MAX_UPLOAD_BYTES + 1 - len(chunks)))
            if not fragment:
                break
            chunks.extend(fragment)
        if len(chunks) > MAX_UPLOAD_BYTES:
            raise AppError(code="INVALID_IMAGE_SIZE", status_code=422, message="Image must be at most 5 MiB.")
        validated = validate_image(bytes(chunks), content_type=file.content_type, filename=file.filename)
    finally:
        await file.close()
    record = service.create_image(principal=principal, product_id=product_id,
                                  image=validated, alt_text=alt_text, sort_order=sort_order,
                                  is_primary=is_primary, ip_address=direct_peer_ip(request))
    private_response(response)
    return ImageResponse(data=_read(record, request))


@router.patch("/{image_id}", response_model=ImageResponse)
def patch_image(product_id: _ProductId, image_id: _ImageId,
                payload: ProductImageMetadataUpdateRequest, principal: _WritePrincipal,
                service: _Service, response: Response, request: Request) -> ImageResponse:
    record = service.update_image(principal=principal, product_id=product_id,
                                  image_id=image_id, payload=payload,
                                  ip_address=direct_peer_ip(request))
    private_response(response)
    return ImageResponse(data=_read(record, request))


@router.delete("/{image_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_image(product_id: _ProductId, image_id: _ImageId, principal: _WritePrincipal,
                 service: _Service, response: Response, request: Request) -> None:
    service.delete_image(principal=principal, product_id=product_id, image_id=image_id,
                         ip_address=direct_peer_ip(request))
    private_response(response)


@router.get("/{image_id}/content", include_in_schema=True)
def admin_image_content(product_id: _ProductId, image_id: _ImageId,
                        principal: _ReadPrincipal, service: _Service) -> Response:
    content, media_type = service.read_admin_content(principal=principal,
                                                     product_id=product_id, image_id=image_id)
    return Response(content=content, media_type=media_type,
                    headers={"Cache-Control": "private, no-store", "Pragma": "no-cache", "X-Content-Type-Options": "nosniff"})


@public_router.get("/{image_id}")
def public_image_content(image_id: _ImageId, service: _Service) -> Response:
    content, media_type = service.read_public_content(image_id=image_id)
    return Response(content=content, media_type=media_type,
                    headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
