"""Safe application errors, HTTP responses and explicit rollback helpers."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


class AppError(Exception):
    """Expected application error that can be returned safely to API clients."""

    def __init__(
        self,
        *,
        code: str,
        message: str,
        status_code: int = 400,
        details: Any | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details
        self.headers = dict(headers or {})


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def private_response_headers(request: Request, *, error: bool = False) -> dict[str, str]:
    """One cache policy for business responses, including dependency failures.

    Public image content keeps its cache lifetime; image errors remain private.
    """
    application = request.scope.get("app")
    settings = getattr(application.state, "settings", None) if application else None
    prefix = getattr(settings, "api_v1_prefix", "/api/v1")
    path = request.url.path.removeprefix(prefix)
    private = path.startswith(
        (
            "/customers/me/cart",
            "/customers/me/checkout",
            "/customers/me/orders",
            "/customers/me/assistant",
            "/admin/inventory/",
            "/admin/orders",
            "/admin/delivery/",
            "/admin/assistant",
            "/admin/support",
            "/admin/knowledge",
        )
    )
    private_error = error and (
        path == "/customers/me"
        or path.startswith(
            (
                "/customers/me/",
                "/admin/catalog/",
                "/media/product-images/",
            )
        )
    )
    if private or private_error:
        return {"Cache-Control": "private, no-store", "Pragma": "no-cache"}
    return {}


def _error_payload(
    *, code: str, message: str, request_id: str | None, details: Any | None = None
) -> dict[str, Any]:
    error: dict[str, Any] = {
        "code": code,
        "message": message,
        "request_id": request_id,
    }
    if details is not None:
        error["details"] = details
    return {"error": error}


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=jsonable_encoder(
            _error_payload(
                code=exc.code,
                message=exc.message,
                details=exc.details,
                request_id=_request_id(request),
            )
        ),
        headers={**exc.headers, **private_response_headers(request, error=True)},
    )


async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    message = exc.detail if isinstance(exc.detail, str) else "The request could not be completed."
    details = None if isinstance(exc.detail, str) else exc.detail
    return JSONResponse(
        status_code=exc.status_code,
        headers={**(exc.headers or {}), **private_response_headers(request, error=True)},
        content=jsonable_encoder(
            _error_payload(
                code="HTTP_ERROR",
                message=message,
                details=details,
                request_id=_request_id(request),
            )
        ),
    )


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    safe_errors = [
        {
            "location": list(error.get("loc", ())),
            "message": error.get("msg", "Invalid value."),
            "type": error.get("type", "validation_error"),
        }
        for error in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        headers=private_response_headers(request, error=True),
        content=jsonable_encoder(
            _error_payload(
                code="VALIDATION_ERROR",
                message="One or more request fields are invalid.",
                details=safe_errors,
                request_id=_request_id(request),
            )
        ),
    )


async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled request error (request_id=%s)", _request_id(request))
    return JSONResponse(
        status_code=500,
        headers=private_response_headers(request, error=True),
        content=jsonable_encoder(
            _error_payload(
                code="INTERNAL_SERVER_ERROR",
                message="An unexpected error occurred.",
                request_id=_request_id(request),
            )
        ),
    )


async def database_error_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    """Return safe, stable responses for database-layer failures.

    SQL text, bound parameters, constraint names and connection details are
    intentionally omitted from client responses.
    """
    request_id = _request_id(request)

    if isinstance(exc, IntegrityError):
        logger.warning(
            "Database integrity conflict (request_id=%s, error_type=%s)",
            request_id,
            type(exc).__name__,
        )
        status_code = 409
        code = "DATA_INTEGRITY_CONFLICT"
        message = "The requested change conflicts with existing data."
    elif isinstance(exc, OperationalError):
        logger.error(
            "Database operation unavailable (request_id=%s, error_type=%s)",
            request_id,
            type(exc).__name__,
        )
        status_code = 503
        code = "DATABASE_UNAVAILABLE"
        message = "The database is temporarily unavailable."
    else:
        logger.error(
            "Database operation failed (request_id=%s, error_type=%s)",
            request_id,
            type(exc).__name__,
        )
        status_code = 500
        code = "DATABASE_OPERATION_FAILED"
        message = "The database operation could not be completed."

    return JSONResponse(
        status_code=status_code,
        headers=private_response_headers(request, error=True),
        content=_error_payload(
            code=code,
            message=message,
            request_id=request_id,
        ),
    )


if TYPE_CHECKING:
    from app.db.unit_of_work import SqlAlchemyUnitOfWork


class ResourceNotFoundError(AppError):
    def __init__(self, resource: str = "Resource") -> None:
        super().__init__(
            code="RESOURCE_NOT_FOUND",
            message=f"{resource} was not found.",
            status_code=404,
        )


class BusinessConflictError(AppError):
    def __init__(
        self, message: str = "The requested operation conflicts with current data."
    ) -> None:
        super().__init__(code="BUSINESS_CONFLICT", message=message, status_code=409)


class InvalidPaginationError(AppError):
    def __init__(self, message: str) -> None:
        super().__init__(
            code="INVALID_PAGINATION",
            message=message,
            status_code=422,
        )


class InvalidCatalogFilterError(AppError):
    def __init__(self, message: str) -> None:
        super().__init__(
            code="INVALID_CATALOG_FILTER",
            message=message,
            status_code=422,
        )


class AuthenticationFailedError(AppError):
    """Generic credential failure that does not reveal account state."""

    def __init__(self) -> None:
        super().__init__(
            code="INVALID_CREDENTIALS",
            message="The supplied credentials are invalid.",
            status_code=401,
        )


class AuthenticationRequiredError(AppError):
    """Generic failure for invalid, revoked or otherwise inactive access sessions."""

    def __init__(self) -> None:
        super().__init__(
            code="AUTHENTICATION_REQUIRED",
            message="Authentication is required or the session is no longer active.",
            status_code=401,
        )


class OriginNotAllowedError(AppError):
    """Reject browser-originated authentication requests from unknown origins."""

    def __init__(self) -> None:
        super().__init__(
            code="ORIGIN_NOT_ALLOWED",
            message="This request origin is not allowed.",
            status_code=403,
        )


class InvalidRefreshTokenError(AppError):
    """Generic refresh failure; does not reveal whether a token was replayed."""

    def __init__(self) -> None:
        super().__init__(
            code="INVALID_REFRESH_TOKEN",
            message="The refresh session is invalid or has expired. Please sign in again.",
            status_code=401,
        )


class PermissionDeniedError(AppError):
    """The authenticated account lacks a required application permission."""

    def __init__(self) -> None:
        super().__init__(
            code="PERMISSION_DENIED",
            message="You do not have permission to perform this operation.",
            status_code=403,
        )


class InvalidEmailVerificationTokenError(AppError):
    """Generic failure for missing, expired, consumed or ineligible verification tokens."""

    def __init__(self) -> None:
        super().__init__(
            code="INVALID_EMAIL_VERIFICATION_TOKEN",
            message=(
                "The verification link is invalid or has expired. Request a new link and try again."
            ),
            status_code=400,
        )


class EmailNotVerifiedError(AppError):
    """Customer login is blocked only when verified-email enforcement is enabled."""

    def __init__(self) -> None:
        super().__init__(
            code="EMAIL_NOT_VERIFIED",
            message="Please verify your email address before signing in.",
            status_code=403,
        )


class InvalidPasswordResetTokenError(AppError):
    """Generic failure for missing, expired, consumed or ineligible reset tokens."""

    def __init__(self) -> None:
        super().__init__(
            code="INVALID_PASSWORD_RESET_TOKEN",
            message=(
                "The password reset link is invalid or has expired. Request a new link "
                "and try again."
            ),
            status_code=400,
        )


class StaffInvitationDeliveryUnavailableError(AppError):
    """Staff accounts cannot be provisioned when invitation delivery is disabled."""

    def __init__(self) -> None:
        super().__init__(
            code="STAFF_INVITATION_DELIVERY_UNAVAILABLE",
            message="Staff invitation email delivery is not configured.",
            status_code=503,
        )


class InvalidStaffInvitationError(AppError):
    """Generic failure for invalid, expired, consumed or ineligible staff invitations."""

    def __init__(self) -> None:
        super().__init__(
            code="INVALID_STAFF_INVITATION",
            message=(
                "The staff invitation is invalid or has expired. Contact your "
                "administrator for a new invitation."
            ),
            status_code=400,
        )


class RateLimitExceededError(AppError):
    """Safe throttling response with a standards-compliant Retry-After header."""

    def __init__(self, *, retry_after_seconds: int, scope: str) -> None:
        super().__init__(
            code="RATE_LIMIT_EXCEEDED",
            message="Too many requests. Please wait before trying again.",
            status_code=429,
            details={"retry_after_seconds": retry_after_seconds},
            headers={"Retry-After": str(max(1, retry_after_seconds))},
        )
        self.scope = scope


class InvalidCustomerEmailChangeTokenError(AppError):
    """Generic failure for invalid, expired, consumed or ineligible email-change tokens."""

    def __init__(self) -> None:
        super().__init__(
            code="INVALID_CUSTOMER_EMAIL_CHANGE_TOKEN",
            message=(
                "The email-change link is invalid or has expired. Request a new link and try again."
            ),
            status_code=400,
        )


class CustomerEmailChangeDeliveryUnavailableError(AppError):
    """Email-change requests cannot be accepted without durable email delivery."""

    def __init__(self) -> None:
        super().__init__(
            code="EMAIL_CHANGE_DELIVERY_UNAVAILABLE",
            message="Email verification is temporarily unavailable. Please try again later.",
            status_code=503,
        )


@contextmanager
def transaction_write(uow: SqlAlchemyUnitOfWork, conflict_message: str) -> Iterator[None]:
    """Translate integrity conflicts and roll back errors; callers own commits."""
    try:
        yield
    except IntegrityError:
        uow.rollback()
        raise BusinessConflictError(conflict_message) from None
    except Exception:
        uow.rollback()
        raise


@contextmanager
def rollback_on_error(uow: SqlAlchemyUnitOfWork) -> Iterator[None]:
    """Roll back failed writes without translating errors or committing."""
    try:
        yield
    except Exception:
        uow.rollback()
        raise
