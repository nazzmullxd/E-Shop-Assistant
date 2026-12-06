"""Authenticated customer account and profile endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.v1.http_helpers import direct_peer_ip, private_response, validate_request_origin, no_store_response
from app.dependencies.authorization import require_permissions
from app.dependencies.services import (
    get_customer_profile_service,
    get_customer_email_change_service,
    get_rate_limit_service,
)
from app.schemas.customer_profile import (
    CustomerProfileRead,
    CustomerProfileResponse,
    CustomerProfileUpdateRequest,
    CustomerEmailChangeStartRequest,
    CustomerEmailChangeVerifyRequest,
    CustomerEmailChangeAcceptedResponse,
    CustomerEmailChangeVerifiedResponse,
)
from app.security.permissions import Permission
from app.services.customer_profile import CustomerEmailChangeService, CustomerProfileService
from app.services.rate_limiting import RateLimitRule, RateLimitService
from app.services.sessions import AuthenticatedPrincipal

router = APIRouter(prefix="/customers")
_CustomerProfilePrincipal = Annotated[
    AuthenticatedPrincipal,
    Depends(require_permissions(Permission.CUSTOMER_PROFILE_READ_OWN)),
]


@router.get(
    "/me",
    response_model=CustomerProfileResponse,
    summary="Get the authenticated customer's profile",
    description=(
        "Returns the current customer's contact and account-verification details. "
        "The account is resolved exclusively from the authenticated session; callers "
        "cannot supply another customer identifier. Saved delivery addresses are "
        "managed by separate customer-address endpoints."
    ),
)
def get_my_customer_profile(
    principal: _CustomerProfilePrincipal,
    service: Annotated[CustomerProfileService, Depends(get_customer_profile_service)],
    response: Response,
) -> CustomerProfileResponse:
    profile = service.get_own_profile(principal=principal)
    private_response(response)
    return CustomerProfileResponse(data=CustomerProfileRead.model_validate(profile))


@router.patch(
    "/me",
    response_model=CustomerProfileResponse,
    summary="Update the authenticated customer's profile",
    description=(
        "Updates the current customer's full name and/or phone number. Email, role, "
        "account status and verification fields are not editable through this endpoint. "
        "Send phone=null to clear the phone number. Changing a phone number clears "
        "its previous verification timestamp. The customer is resolved exclusively "
        "from the authenticated session."
    ),
)
def update_my_customer_profile(
    payload: CustomerProfileUpdateRequest,
    principal: Annotated[
        AuthenticatedPrincipal,
        Depends(require_permissions(Permission.CUSTOMER_PROFILE_UPDATE_OWN)),
    ],
    service: Annotated[CustomerProfileService, Depends(get_customer_profile_service)],
    response: Response,
) -> CustomerProfileResponse:
    profile = service.update_own_profile(
        principal=principal,
        updates=payload.model_dump(exclude_unset=True),
    )
    private_response(response)
    return CustomerProfileResponse(data=CustomerProfileRead.model_validate(profile))


_CUSTOMER_EMAIL_CHANGE_MESSAGE = (
    "If the address is eligible, a verification link will be sent. "
    "Your current email address will remain unchanged until verification succeeds."
)


@router.post(
    "/me/email-change",
    response_model=CustomerEmailChangeAcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Request a customer email-address change",
    description=(
        "Requires the customer's current password. A one-time verification message is queued "
        "for the new address. The account email remains unchanged until the token is verified. "
        "The response is generic to avoid revealing whether an address is already in use."
    ),
)
def request_my_email_change(
    payload: CustomerEmailChangeStartRequest,
    request: Request,
    response: Response,
    principal: Annotated[
        AuthenticatedPrincipal,
        Depends(require_permissions(Permission.CUSTOMER_EMAIL_CHANGE_OWN)),
    ],
    service: Annotated[CustomerEmailChangeService, Depends(get_customer_email_change_service)],
    rate_limiter: Annotated[RateLimitService, Depends(get_rate_limit_service)],
) -> CustomerEmailChangeAcceptedResponse:
    validate_request_origin(request)
    client_ip = direct_peer_ip(request) or "unknown"
    normalized_email = str(payload.new_email).strip().lower()
    rate_limiter.enforce(
        [
            RateLimitRule("customer.email_change.account", str(principal.user.id), 3, 3600),
            RateLimitRule("customer.email_change.target", normalized_email, 5, 3600),
            RateLimitRule("customer.email_change.ip", client_ip, 20, 3600),
        ],
        request_id=getattr(request.state, "request_id", None),
    )
    service.request_email_change(
        principal=principal,
        new_email=normalized_email,
        current_password=payload.current_password,
        ip_address=direct_peer_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=getattr(request.state, "request_id", None),
    )
    no_store_response(response)
    return CustomerEmailChangeAcceptedResponse(
        data={"message": _CUSTOMER_EMAIL_CHANGE_MESSAGE}
    )


@router.post(
    "/me/email-change/verify",
    response_model=CustomerEmailChangeVerifiedResponse,
    summary="Verify and complete a customer email-address change",
    description=(
        "Consumes a one-time token issued for the authenticated customer. The new address "
        "is applied and marked verified atomically. Other active sessions are revoked; the "
        "current session is retained."
    ),
)
def verify_my_email_change(
    payload: CustomerEmailChangeVerifyRequest,
    request: Request,
    response: Response,
    principal: Annotated[
        AuthenticatedPrincipal,
        Depends(require_permissions(Permission.CUSTOMER_EMAIL_CHANGE_OWN)),
    ],
    service: Annotated[CustomerEmailChangeService, Depends(get_customer_email_change_service)],
    rate_limiter: Annotated[RateLimitService, Depends(get_rate_limit_service)],
) -> CustomerEmailChangeVerifiedResponse:
    validate_request_origin(request)
    client_ip = direct_peer_ip(request) or "unknown"
    rate_limiter.enforce(
        [
            RateLimitRule("customer.email_change.verify.ip", client_ip, 60, 3600),
            RateLimitRule("customer.email_change.verify.token", payload.token, 10, 3600),
        ],
        request_id=getattr(request.state, "request_id", None),
    )
    result = service.verify_email_change(
        principal=principal,
        raw_token=payload.token,
        ip_address=direct_peer_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=getattr(request.state, "request_id", None),
    )
    no_store_response(response)
    return CustomerEmailChangeVerifiedResponse(
        data={
            "message": "Your email address has been changed and verified.",
            "profile": CustomerProfileRead.model_validate(result.user),
        }
    )
