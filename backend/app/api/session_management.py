"""Authenticated users' own session history and session-revocation endpoints."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response, status

from app.api.http import (
    clear_refresh_cookie,
    direct_peer_ip,
    pagination_meta,
    private_response,
    validate_request_origin,
)
from app.dependencies import get_current_principal, get_session_service
from app.schemas.authentication import (
    SessionHistoryData,
    SessionHistoryItem,
    SessionHistoryResponse,
    SessionPaginationMeta,
    SessionRevocationData,
    SessionRevocationResponse,
)
from app.services.auth_audit import classify_client, mask_ip_address
from app.services.sessions import AuthenticatedPrincipal, SessionService

router = APIRouter(prefix="/auth/sessions")


def _status(session, *, now: datetime) -> str:  # noqa: ANN001
    if session.revoked_at is not None:
        return "revoked"
    if session.expires_at <= now:
        return "expired"
    return "active"


@router.get(
    "",
    response_model=SessionHistoryResponse,
    summary="List the current account's sessions",
    description=(
        "Returns current and historical sessions belonging only to the authenticated account. "
        "Raw refresh tokens and full IP addresses are never returned."
    ),
)
def list_my_sessions(
    response: Response,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    service: Annotated[SessionService, Depends(get_session_service)],
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    session_status: Annotated[
        Literal["all", "active", "revoked", "expired"], Query(alias="status")
    ] = "all",
) -> SessionHistoryResponse:
    now = datetime.now(UTC)
    private_response(response)
    result = service.list_sessions(
        user_id=principal.user.id,
        page=page,
        page_size=page_size,
        status_filter=session_status,
        now=now,
    )
    items: list[SessionHistoryItem] = []
    for session in result.items:
        client = classify_client(session.user_agent)
        items.append(
            SessionHistoryItem(
                id=session.id,
                created_at=session.created_at,
                last_used_at=session.last_used_at,
                expires_at=session.expires_at,
                revoked_at=session.revoked_at,
                status=_status(session, now=now),
                is_current=session.id == principal.session.id,
                browser=client["browser"],
                platform=client["platform"],
                device_type=client["device_type"],
                ip_address_masked=mask_ip_address(session.ip_address),
            )
        )
    return SessionHistoryResponse(
        data=SessionHistoryData(
            items=items,
            pagination=pagination_meta(
                result.page, result.page_size, result.total, SessionPaginationMeta
            ),
        )
    )


@router.post(
    "/revoke-others",
    response_model=SessionRevocationResponse,
    summary="Revoke all other active sessions",
    description=(
        "Revokes every other active session while preserving the current authenticated session."
    ),
)
def revoke_other_sessions(
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    service: Annotated[SessionService, Depends(get_session_service)],
) -> SessionRevocationResponse:
    validate_request_origin(request, required=True)
    result = service.revoke_other_sessions(
        user_id=principal.user.id,
        current_session_id=principal.session.id,
        ip_address=direct_peer_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=getattr(request.state, "request_id", None),
    )
    return SessionRevocationResponse(
        data=SessionRevocationData(
            revoked_count=result.revoked_count,
            message="Other active sessions have been revoked.",
        )
    )


@router.delete(
    "/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke one of the current account's sessions",
    description=(
        "Revokes a session only when it belongs to the authenticated account. "
        "Revoking the current session also clears this browser's refresh cookie."
    ),
)
def revoke_one_session(
    session_id: int,
    request: Request,
    response: Response,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    service: Annotated[SessionService, Depends(get_session_service)],
) -> Response:
    validate_request_origin(request, required=True)
    service.revoke_session(
        user_id=principal.user.id,
        session_id=session_id,
        ip_address=direct_peer_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=getattr(request.state, "request_id", None),
    )
    if session_id == principal.session.id:
        clear_refresh_cookie(response=response, request=request)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
