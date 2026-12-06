"""Super Admin-only, paginated authentication security-event history."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app.api.v1.http_helpers import private_response, pagination_meta
from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.dependencies.authorization import require_permissions
from app.dependencies.services import get_unit_of_work
from app.schemas.authentication import (
    AuthenticationAuditEventRead,
    AuthenticationAuditListData,
    AuthenticationAuditListResponse,
    AuthenticationAuditPagination,
)
from app.security.permissions import Permission
from app.services.auth_audit import mask_ip_address, public_auth_metadata
from app.services.sessions import AuthenticatedPrincipal

router = APIRouter(prefix="/admin/auth-events")
_AuthAuditPrincipal = Annotated[
    AuthenticatedPrincipal,
    Depends(require_permissions(Permission.AUTH_AUDIT_READ)),
]


@router.get(
    "",
    response_model=AuthenticationAuditListResponse,
    summary="List authentication security events",
    description=(
        "Returns paginated authentication events. Access is restricted to Super Admin. "
        "IP addresses are masked and event metadata excludes credentials, tokens, email addresses and raw user-agent strings."
    ),
)
def list_authentication_events(
    response: Response,
    principal: _AuthAuditPrincipal,
    uow: Annotated[SqlAlchemyUnitOfWork, Depends(get_unit_of_work)],
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    action: Annotated[str | None, Query(min_length=5, max_length=100, pattern=r"^auth\.")] = None,
    actor_user_id: Annotated[int | None, Query(ge=1)] = None,
    from_date: datetime | None = None,
    to_date: datetime | None = None,
) -> AuthenticationAuditListResponse:
    if (from_date is not None and (from_date.tzinfo is None or from_date.utcoffset() is None)) or (
        to_date is not None and (to_date.tzinfo is None or to_date.utcoffset() is None)
    ):
        from fastapi import HTTPException

        raise HTTPException(status_code=422, detail="Date filters must include a timezone offset.")
    if from_date is not None and to_date is not None and from_date >= to_date:
        from fastapi import HTTPException

        raise HTTPException(status_code=422, detail="from_date must be earlier than to_date.")

    private_response(response)
    events, total = uow.audit_logs.list_authentication_events(
        offset=(page - 1) * page_size,
        limit=page_size,
        action=action,
        actor_user_id=actor_user_id,
        from_date=from_date,
        to_date=to_date,
    )
    return AuthenticationAuditListResponse(
        data=AuthenticationAuditListData(
            items=[
                AuthenticationAuditEventRead(
                    id=event.id,
                    actor_user_id=event.actor_user_id,
                    action=event.action,
                    session_id=event.entity_id,
                    ip_address_masked=mask_ip_address(event.ip_address),
                    metadata=public_auth_metadata(event.after_data),
                    created_at=event.created_at,
                )
                for event in events
            ],
            pagination=pagination_meta(page, page_size, total, AuthenticationAuditPagination),
        )
    )
