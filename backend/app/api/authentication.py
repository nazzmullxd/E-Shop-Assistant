"""Customer and staff login endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import JSONResponse

from app.api.http import (
    clear_refresh_cookie,
    direct_peer_ip,
    no_store_response,
    private_response,
    validate_request_origin,
)
from app.config import Settings
from app.dependencies import (
    get_current_principal,
    get_customer_registration_service,
    get_login_service,
    get_password_recovery_service,
    get_rate_limit_service,
    get_refresh_service,
    get_session_service,
    get_staff_administration_service,
)
from app.errors import InvalidRefreshTokenError
from app.schemas.authentication import (
    AuthenticatedUserRead,
    CurrentPermissionsData,
    CurrentPermissionsResponse,
    CurrentUserResponse,
    CustomerLoginRequest,
    CustomerRegistrationRequest,
    EmailVerificationRequest,
    EmailVerificationResponse,
    ForgotPasswordRequest,
    GenericRegistrationResponse,
    LoginData,
    LoginResponse,
    PasswordRecoveryMessageResponse,
    RefreshData,
    RefreshResponse,
    ResendEmailVerificationRequest,
    ResetPasswordRequest,
    StaffLoginRequest,
)
from app.schemas.staff import StaffInvitationAcceptedResponse, StaffInvitationAcceptRequest
from app.security.permissions import permissions_for_role
from app.services.authentication import LoginResult, LoginService, RefreshResult, RefreshService
from app.services.rate_limiting import RateLimitRule, RateLimitService
from app.services.registration import CustomerRegistrationService, PasswordRecoveryService
from app.services.sessions import AuthenticatedPrincipal, SessionService
from app.services.staff_administration import StaffAdministrationService

router = APIRouter(prefix="/auth")


_GENERIC_REGISTRATION_MESSAGE = (
    "If the address is eligible, an email verification link will be sent."
)
_GENERIC_PASSWORD_RECOVERY_MESSAGE = (
    "If the address is registered and eligible, password reset instructions will be sent."
)


@router.post(
    "/customer/register",
    response_model=GenericRegistrationResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Register a customer account",
    description=(
        "Creates a customer account only. The role is assigned by the server and cannot "
        "be supplied by the caller. The response is intentionally generic to avoid "
        "revealing whether an email address is already registered."
    ),
)
def register_customer(
    payload: CustomerRegistrationRequest,
    request: Request,
    service: Annotated[CustomerRegistrationService, Depends(get_customer_registration_service)],
    rate_limiter: Annotated[RateLimitService, Depends(get_rate_limit_service)],
) -> GenericRegistrationResponse:
    validate_request_origin(request)
    rate_limiter.enforce(
        [
            RateLimitRule(
                "auth.customer.register.ip", direct_peer_ip(request) or "unknown", 20, 3600
            ),
            RateLimitRule(
                "auth.customer.register.email", str(payload.email).strip().casefold(), 3, 3600
            ),
        ],
        request_id=getattr(request.state, "request_id", None),
    )
    service.register(
        full_name=payload.full_name,
        email=str(payload.email),
        phone=payload.phone,
        password=payload.password,
        ip_address=direct_peer_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=getattr(request.state, "request_id", None),
    )
    return GenericRegistrationResponse(data={"message": _GENERIC_REGISTRATION_MESSAGE})


@router.post(
    "/email/verify",
    response_model=EmailVerificationResponse,
    summary="Verify a customer email address",
    description=(
        "Consumes a one-time email-verification token and marks the customer email as verified."
    ),
)
def verify_customer_email(
    payload: EmailVerificationRequest,
    request: Request,
    response: Response,
    service: Annotated[CustomerRegistrationService, Depends(get_customer_registration_service)],
    rate_limiter: Annotated[RateLimitService, Depends(get_rate_limit_service)],
) -> EmailVerificationResponse:
    validate_request_origin(request)
    rate_limiter.enforce(
        [
            RateLimitRule("auth.email.verify.ip", direct_peer_ip(request) or "unknown", 60, 3600),
            RateLimitRule("auth.email.verify.token", payload.token, 10, 3600),
        ],
        request_id=getattr(request.state, "request_id", None),
    )
    service.verify_email(
        raw_token=payload.token,
        ip_address=direct_peer_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=getattr(request.state, "request_id", None),
    )
    no_store_response(response)
    return EmailVerificationResponse(data={"message": "Your email address has been verified."})


@router.post(
    "/email/resend-verification",
    response_model=GenericRegistrationResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Resend a customer email-verification link",
    description=(
        "Reissues a verification link when the address belongs to an active, unverified "
        "customer. The response is identical for unknown, verified and staff addresses."
    ),
)
def resend_customer_email_verification(
    payload: ResendEmailVerificationRequest,
    request: Request,
    service: Annotated[CustomerRegistrationService, Depends(get_customer_registration_service)],
    rate_limiter: Annotated[RateLimitService, Depends(get_rate_limit_service)],
) -> GenericRegistrationResponse:
    validate_request_origin(request)
    rate_limiter.enforce(
        [
            RateLimitRule("auth.email.resend.ip", direct_peer_ip(request) or "unknown", 20, 3600),
            RateLimitRule(
                "auth.email.resend.email", str(payload.email).strip().casefold(), 3, 3600
            ),
        ],
        request_id=getattr(request.state, "request_id", None),
    )
    service.resend_verification(
        email=str(payload.email),
        ip_address=direct_peer_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=getattr(request.state, "request_id", None),
    )
    return GenericRegistrationResponse(data={"message": _GENERIC_REGISTRATION_MESSAGE})


def _set_login_response(
    *,
    result: LoginResult,
    response: Response,
    request: Request,
) -> LoginResponse:
    _set_refresh_cookie(result=result, response=response, request=request)
    return LoginResponse(
        data=LoginData(
            access_token=result.access_token.token,
            token_type="bearer",
            expires_in=result.access_token.expires_in,
            password_change_recommended=result.password_change_recommended,
            user=AuthenticatedUserRead.model_validate(result.user),
        )
    )


@router.post(
    "/password/forgot",
    response_model=PasswordRecoveryMessageResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Request a password reset link",
    description=(
        "Requests a one-time password-reset link. The response is identical for "
        "unknown, inactive and eligible addresses to prevent account enumeration."
    ),
)
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    response: Response,
    service: Annotated[PasswordRecoveryService, Depends(get_password_recovery_service)],
    rate_limiter: Annotated[RateLimitService, Depends(get_rate_limit_service)],
) -> PasswordRecoveryMessageResponse:
    validate_request_origin(request)
    rate_limiter.enforce(
        [
            RateLimitRule(
                "auth.password.forgot.ip", direct_peer_ip(request) or "unknown", 20, 3600
            ),
            RateLimitRule(
                "auth.password.forgot.email", str(payload.email).strip().casefold(), 3, 3600
            ),
        ],
        request_id=getattr(request.state, "request_id", None),
    )
    service.request_reset(
        email=str(payload.email),
        ip_address=direct_peer_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=getattr(request.state, "request_id", None),
    )
    no_store_response(response)
    return PasswordRecoveryMessageResponse(data={"message": _GENERIC_PASSWORD_RECOVERY_MESSAGE})


@router.post(
    "/password/reset",
    response_model=PasswordRecoveryMessageResponse,
    summary="Reset a password using a one-time link",
    description=(
        "Consumes a valid one-time reset token, stores a new Argon2id password hash, "
        "invalidates all outstanding reset tokens and revokes every active session."
    ),
)
def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    response: Response,
    service: Annotated[PasswordRecoveryService, Depends(get_password_recovery_service)],
    rate_limiter: Annotated[RateLimitService, Depends(get_rate_limit_service)],
) -> PasswordRecoveryMessageResponse:
    validate_request_origin(request)
    rate_limiter.enforce(
        [
            RateLimitRule("auth.password.reset.ip", direct_peer_ip(request) or "unknown", 30, 3600),
            RateLimitRule("auth.password.reset.token", payload.token, 10, 3600),
        ],
        request_id=getattr(request.state, "request_id", None),
    )
    service.reset_password(
        raw_token=payload.token,
        new_password=payload.new_password,
        ip_address=direct_peer_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=getattr(request.state, "request_id", None),
    )
    # The reset revokes every persisted session. Clear this browser's cookie as
    # well so it does not keep presenting a refresh token for a revoked session.
    clear_refresh_cookie(response=response, request=request)
    return PasswordRecoveryMessageResponse(
        data={"message": "Your password has been reset. Please sign in using your new password."}
    )


@router.post(
    "/staff/invitation/accept",
    response_model=StaffInvitationAcceptedResponse,
    summary="Accept a staff invitation and set the initial password",
    description=(
        "Consumes a one-time invitation issued by a Super Admin, verifies the invited "
        "staff email, sets the initial Argon2id password and activates the account. "
        "The staff member must sign in separately after acceptance."
    ),
)
def accept_staff_invitation(
    payload: StaffInvitationAcceptRequest,
    request: Request,
    response: Response,
    service: Annotated[StaffAdministrationService, Depends(get_staff_administration_service)],
    rate_limiter: Annotated[RateLimitService, Depends(get_rate_limit_service)],
) -> StaffInvitationAcceptedResponse:
    validate_request_origin(request)
    rate_limiter.enforce(
        [
            RateLimitRule(
                "auth.staff_invitation.accept.ip", direct_peer_ip(request) or "unknown", 30, 3600
            ),
            RateLimitRule("auth.staff_invitation.accept.token", payload.token, 10, 3600),
        ],
        request_id=getattr(request.state, "request_id", None),
    )
    service.accept_invitation(
        raw_token=payload.token,
        new_password=payload.new_password,
        ip_address=direct_peer_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=getattr(request.state, "request_id", None),
    )
    no_store_response(response)
    return StaffInvitationAcceptedResponse(
        data={"message": "Your staff account is ready. You can now sign in."}
    )


@router.post(
    "/customer/login",
    response_model=LoginResponse,
    summary="Authenticate a customer",
    description=(
        "Authenticates a customer using the registered email and password. "
        "Returns a short-lived access token and sets the opaque refresh token "
        "in an HttpOnly cookie."
    ),
)
def customer_login(
    payload: CustomerLoginRequest,
    request: Request,
    response: Response,
    service: Annotated[LoginService, Depends(get_login_service)],
    rate_limiter: Annotated[RateLimitService, Depends(get_rate_limit_service)],
) -> LoginResponse:
    validate_request_origin(request)
    rate_limiter.enforce(
        [
            RateLimitRule("auth.customer.login.ip", direct_peer_ip(request) or "unknown", 60, 900),
            RateLimitRule(
                "auth.customer.login.email", str(payload.email).strip().casefold(), 10, 900
            ),
        ],
        request_id=getattr(request.state, "request_id", None),
    )
    result = service.customer_login(
        email=str(payload.email),
        password=payload.password,
        user_agent=request.headers.get("user-agent"),
        ip_address=direct_peer_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )
    return _set_login_response(result=result, response=response, request=request)


@router.post(
    "/staff/login",
    response_model=LoginResponse,
    summary="Authenticate a staff member",
    description=(
        "Authenticates a staff member using the staff username and password. "
        "Only support, inventory, manager and super-admin roles are accepted. "
        "The refresh token is set in an HttpOnly cookie."
    ),
)
def staff_login(
    payload: StaffLoginRequest,
    request: Request,
    response: Response,
    service: Annotated[LoginService, Depends(get_login_service)],
    rate_limiter: Annotated[RateLimitService, Depends(get_rate_limit_service)],
) -> LoginResponse:
    validate_request_origin(request)
    rate_limiter.enforce(
        [
            RateLimitRule("auth.staff.login.ip", direct_peer_ip(request) or "unknown", 30, 900),
            RateLimitRule("auth.staff.login.username", payload.username.strip().casefold(), 8, 900),
        ],
        request_id=getattr(request.state, "request_id", None),
    )
    result = service.staff_login(
        username=payload.username,
        password=payload.password,
        user_agent=request.headers.get("user-agent"),
        ip_address=direct_peer_ip(request),
        request_id=getattr(request.state, "request_id", None),
    )
    return _set_login_response(result=result, response=response, request=request)


def _set_refresh_cookie(
    *, result: LoginResult | RefreshResult, response: Response, request: Request
) -> None:
    settings: Settings = request.app.state.settings
    response.set_cookie(
        key=settings.auth_refresh_cookie_name,
        value=result.refresh_token.token,
        max_age=settings.auth_refresh_token_days * 24 * 60 * 60,
        expires=result.refresh_token.expires_at,
        path=f"{settings.api_v1_prefix.rstrip('/')}/auth",
        secure=settings.app_env in {"staging", "production"},
        httponly=True,
        samesite="lax",
    )
    no_store_response(response)


@router.post(
    "/refresh",
    response_model=RefreshResponse,
    summary="Rotate the current refresh token",
    description=(
        "Validates the HttpOnly refresh cookie, rotates it atomically, and returns "
        "a new short-lived access token. "
        "Reused or invalidated refresh tokens revoke their owning session."
    ),
)
def refresh_session(
    request: Request,
    response: Response,
    service: Annotated[RefreshService, Depends(get_refresh_service)],
    rate_limiter: Annotated[RateLimitService, Depends(get_rate_limit_service)],
) -> RefreshResponse:
    validate_request_origin(request, required=True)
    settings: Settings = request.app.state.settings
    raw_token = request.cookies.get(settings.auth_refresh_cookie_name)
    rate_limiter.enforce(
        [
            RateLimitRule("auth.refresh.ip", direct_peer_ip(request) or "unknown", 120, 60),
            RateLimitRule("auth.refresh.token", raw_token or "missing", 30, 60),
        ],
        request_id=getattr(request.state, "request_id", None),
    )
    try:
        result = service.refresh(
            raw_refresh_token=raw_token,
            ip_address=direct_peer_ip(request),
            user_agent=request.headers.get("user-agent"),
            request_id=getattr(request.state, "request_id", None),
        )
    except InvalidRefreshTokenError as exc:
        error_response = JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "request_id": getattr(request.state, "request_id", None),
                }
            },
        )
        clear_refresh_cookie(response=error_response, request=request)
        return error_response

    _set_refresh_cookie(result=result, response=response, request=request)
    return RefreshResponse(
        data=RefreshData(
            access_token=result.access_token.token,
            token_type="bearer",
            expires_in=result.access_token.expires_in,
            user=AuthenticatedUserRead.model_validate(result.user),
        )
    )


@router.get(
    "/permissions",
    response_model=CurrentPermissionsResponse,
    summary="Get the current account's effective permissions",
    description=(
        "Returns the permission identifiers assigned to the authenticated account's "
        "current database role. This endpoint is intended for capability-aware client "
        "navigation; every protected API must still enforce permissions server-side."
    ),
)
def current_permissions(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    response: Response,
) -> CurrentPermissionsResponse:
    private_response(response)
    return CurrentPermissionsResponse(
        data=CurrentPermissionsData(
            role=principal.user.role,
            permissions=sorted(
                permission.value for permission in permissions_for_role(principal.user.role)
            ),
        )
    )


@router.get(
    "/me",
    response_model=CurrentUserResponse,
    summary="Get the current authenticated account",
    description=(
        "Returns the account associated with the bearer token after checking "
        "the token's persisted session, current account status and current database role."
    ),
)
def current_account(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    response: Response,
) -> CurrentUserResponse:
    private_response(response)
    return CurrentUserResponse(data=AuthenticatedUserRead.model_validate(principal.user))


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Log out the current browser session",
    description=(
        "Revokes the session represented by the HttpOnly refresh cookie and clears "
        "the cookie. The endpoint requires an allowed Origin. It remains usable "
        "when the short-lived access token has expired."
    ),
)
def logout_current_session(
    request: Request,
    response: Response,
    service: Annotated[SessionService, Depends(get_session_service)],
) -> Response:
    validate_request_origin(request, required=True)
    settings: Settings = request.app.state.settings
    service.logout_by_refresh_token(
        raw_refresh_token=request.cookies.get(settings.auth_refresh_cookie_name),
        ip_address=direct_peer_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=getattr(request.state, "request_id", None),
    )
    clear_refresh_cookie(response=response, request=request)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.post(
    "/logout-all",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Log out all sessions for the current account",
    description=(
        "Revokes every active persisted session belonging to the authenticated account, "
        "including the current session, and clears the current browser refresh cookie."
    ),
)
def logout_all_sessions(
    request: Request,
    response: Response,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    service: Annotated[SessionService, Depends(get_session_service)],
) -> Response:
    validate_request_origin(request, required=True)
    service.logout_all_sessions(
        user_id=principal.user.id,
        current_session_id=principal.session.id,
        ip_address=direct_peer_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=getattr(request.state, "request_id", None),
    )
    clear_refresh_cookie(response=response, request=request)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
