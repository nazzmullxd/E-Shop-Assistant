"""Shared HTTP response, pagination and authentication-cookie helpers."""
from ipaddress import ip_address
from math import ceil

from fastapi import Request, Response, status

from app.schemas.catalog import PaginationMeta
from app.core.config import Settings
from app.services.errors import OriginNotAllowedError


def private_response(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


def no_store_response(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"


def idempotent_write_response(response: Response, replayed: bool) -> None:
    private_response(response)
    response.headers["Idempotent-Replayed"] = "true" if replayed else "false"
    response.status_code = status.HTTP_200_OK if replayed else status.HTTP_201_CREATED


def direct_peer_ip(request: Request) -> str | None:
    """Use the direct peer, not untrusted forwarded headers."""
    if request.client is None:
        return None
    try:
        return str(ip_address(request.client.host))
    except ValueError:
        return None


def pagination_meta(page: int, page_size: int, total: int,
                    model: type[PaginationMeta] = PaginationMeta) -> PaginationMeta:
    pages = ceil(total / page_size) if total else 0
    return model(page=page, page_size=page_size, total_items=total,
                          total_pages=pages, has_next=page < pages,
                          has_previous=page > 1 and total > 0)


def validate_request_origin(request: Request, *, required: bool = False) -> None:
    """Validate browser origins; cookie-authenticated refresh requires an Origin."""
    origin = request.headers.get("origin")
    if origin is None:
        if required:
            raise OriginNotAllowedError()
        return
    normalized = origin.strip().rstrip("/")
    allowed = {value.strip().rstrip("/") for value in request.app.state.settings.cors_origins}
    if not normalized or normalized not in allowed:
        raise OriginNotAllowedError()


def clear_refresh_cookie(*, response: Response, request: Request) -> None:
    settings: Settings = request.app.state.settings
    response.delete_cookie(
        key=settings.auth_refresh_cookie_name,
        path=f"{settings.api_v1_prefix.rstrip('/')}/auth",
        secure=settings.app_env in {"staging", "production"},
        httponly=True,
        samesite="lax",
    )
    no_store_response(response)

