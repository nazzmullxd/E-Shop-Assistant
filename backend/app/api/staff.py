"""Super Admin-only staff account administration endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status

from app.api.http import direct_peer_ip, pagination_meta
from app.dependencies import (
    get_rate_limit_service,
    get_staff_administration_service,
    require_permissions,
)
from app.errors import StaffInvitationDeliveryUnavailableError
from app.schemas.staff import (
    StaffCreateRequest,
    StaffInvitationData,
    StaffInvitationResponse,
    StaffListData,
    StaffListResponse,
    StaffMemberRead,
    StaffMutationData,
    StaffMutationResponse,
    StaffPaginationMeta,
    StaffRole,
    StaffRoleUpdateRequest,
    StaffStatusUpdateRequest,
)
from app.security.permissions import Permission
from app.services.rate_limiting import RateLimitRule, RateLimitService
from app.services.sessions import AuthenticatedPrincipal
from app.services.staff_administration import StaffAdministrationService

router = APIRouter(prefix="/admin/staff")
_StaffAdminPrincipal = Annotated[
    AuthenticatedPrincipal,
    Depends(require_permissions(Permission.TEAM_MANAGE)),
]


def _require_invitation_delivery(request: Request) -> None:
    settings = request.app.state.settings
    if settings.email_delivery_mode == "disabled" or not settings.email_outbox_enabled:
        raise StaffInvitationDeliveryUnavailableError()


@router.get(
    "",
    response_model=StaffListResponse,
    summary="List and filter staff accounts",
    description=(
        "Returns a paginated list of support, inventory, manager and Super Admin accounts. "
        "Only a currently active Super Admin can access this endpoint."
    ),
)
def list_staff(
    principal: _StaffAdminPrincipal,
    service: Annotated[StaffAdministrationService, Depends(get_staff_administration_service)],
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    role: StaffRole | None = None,
    is_active: bool | None = None,
    q: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
) -> StaffListResponse:
    result = service.list_staff(
        actor_id=principal.user.id,
        page=page,
        page_size=page_size,
        role=role,
        is_active=is_active,
        search=q,
    )
    return StaffListResponse(
        data=StaffListData(
            items=[StaffMemberRead.model_validate(item) for item in result.items],
            pagination=pagination_meta(
                result.page, result.page_size, result.total, StaffPaginationMeta
            ),
        )
    )


@router.post(
    "",
    response_model=StaffInvitationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a staff account and send an invitation",
    description=(
        "Creates a pending staff account. The invitee chooses their own password through "
        "a one-time email invitation; no password is displayed to the administrator. "
        "The account remains inactive until the invitation is accepted."
    ),
)
def create_staff(
    payload: StaffCreateRequest,
    request: Request,
    principal: _StaffAdminPrincipal,
    service: Annotated[StaffAdministrationService, Depends(get_staff_administration_service)],
    rate_limiter: Annotated[RateLimitService, Depends(get_rate_limit_service)],
) -> StaffInvitationResponse:
    _require_invitation_delivery(request)
    rate_limiter.enforce(
        [
            RateLimitRule("admin.staff.create.ip", direct_peer_ip(request) or "unknown", 60, 3600),
            RateLimitRule("admin.staff.create.actor", str(principal.user.id), 30, 3600),
            RateLimitRule(
                "admin.staff.create.email", str(payload.email).strip().casefold(), 5, 3600
            ),
        ],
        request_id=getattr(request.state, "request_id", None),
    )
    result = service.create_staff(
        actor_id=principal.user.id,
        full_name=payload.full_name,
        username=payload.username,
        email=str(payload.email),
        phone=payload.phone,
        role=payload.role,
        ip_address=direct_peer_ip(request),
    )
    return StaffInvitationResponse(
        data=StaffInvitationData(
            staff=StaffMemberRead.model_validate(result.staff),
            message=(
                "Staff account created. An invitation has been queued; the account "
                "becomes active after acceptance."
            ),
        )
    )


@router.patch(
    "/{staff_id}/role",
    response_model=StaffMutationResponse,
    summary="Change a staff member's role",
    description=(
        "Changes a staff role and revokes that staff member's active sessions. A "
        "Super Admin cannot change their own role, and the last active Super Admin "
        "cannot be demoted."
    ),
)
def update_staff_role(
    staff_id: int,
    payload: StaffRoleUpdateRequest,
    request: Request,
    principal: _StaffAdminPrincipal,
    service: Annotated[StaffAdministrationService, Depends(get_staff_administration_service)],
    rate_limiter: Annotated[RateLimitService, Depends(get_rate_limit_service)],
) -> StaffMutationResponse:
    rate_limiter.enforce(
        [
            RateLimitRule("admin.staff.role.ip", direct_peer_ip(request) or "unknown", 120, 3600),
            RateLimitRule("admin.staff.role.actor", str(principal.user.id), 60, 3600),
        ],
        request_id=getattr(request.state, "request_id", None),
    )
    result = service.update_staff_role(
        actor_id=principal.user.id,
        staff_id=staff_id,
        new_role=payload.role,
        ip_address=direct_peer_ip(request),
    )
    return StaffMutationResponse(
        data=StaffMutationData(
            staff=StaffMemberRead.model_validate(result.staff),
            message="Staff role updated. Existing sessions were revoked.",
        )
    )


@router.patch(
    "/{staff_id}/status",
    response_model=StaffMutationResponse,
    summary="Activate or deactivate a staff account",
    description=(
        "Deactivation revokes active sessions and pending invitations. Pending "
        "invitations must be accepted rather than manually activated. The last "
        "active Super Admin cannot be deactivated."
    ),
)
def update_staff_status(
    staff_id: int,
    payload: StaffStatusUpdateRequest,
    request: Request,
    principal: _StaffAdminPrincipal,
    service: Annotated[StaffAdministrationService, Depends(get_staff_administration_service)],
    rate_limiter: Annotated[RateLimitService, Depends(get_rate_limit_service)],
) -> StaffMutationResponse:
    rate_limiter.enforce(
        [
            RateLimitRule("admin.staff.status.ip", direct_peer_ip(request) or "unknown", 120, 3600),
            RateLimitRule("admin.staff.status.actor", str(principal.user.id), 60, 3600),
        ],
        request_id=getattr(request.state, "request_id", None),
    )
    result = service.set_staff_active(
        actor_id=principal.user.id,
        staff_id=staff_id,
        is_active=payload.is_active,
        ip_address=direct_peer_ip(request),
    )
    message = (
        "Staff account activated."
        if payload.is_active
        else "Staff account deactivated or pending invitation cancelled."
    )
    return StaffMutationResponse(
        data=StaffMutationData(staff=StaffMemberRead.model_validate(result.staff), message=message)
    )


@router.post(
    "/{staff_id}/resend-invitation",
    response_model=StaffInvitationResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Resend or reissue a pending staff invitation",
    description=(
        "Rotates the pending invitation token for an inactive, not-yet-verified staff account. "
        "The previous invitation is revoked and cannot be used."
    ),
)
def resend_staff_invitation(
    staff_id: int,
    request: Request,
    principal: _StaffAdminPrincipal,
    service: Annotated[StaffAdministrationService, Depends(get_staff_administration_service)],
    rate_limiter: Annotated[RateLimitService, Depends(get_rate_limit_service)],
) -> StaffInvitationResponse:
    _require_invitation_delivery(request)
    rate_limiter.enforce(
        [
            RateLimitRule(
                "admin.staff.invitation.ip", direct_peer_ip(request) or "unknown", 30, 3600
            ),
            RateLimitRule("admin.staff.invitation.actor", str(principal.user.id), 30, 3600),
            RateLimitRule("admin.staff.invitation.target", str(staff_id), 5, 3600),
        ],
        request_id=getattr(request.state, "request_id", None),
    )
    result = service.resend_invitation(
        actor_id=principal.user.id,
        staff_id=staff_id,
        ip_address=direct_peer_ip(request),
    )
    return StaffInvitationResponse(
        data=StaffInvitationData(
            staff=StaffMemberRead.model_validate(result.staff),
            message=(
                "A new staff invitation has been queued. Previous invitation links are invalid."
            ),
        )
    )
