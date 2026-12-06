"""Safe application errors raised by service-layer use cases."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING

from sqlalchemy.exc import IntegrityError

from app.core.exceptions import AppError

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
    def __init__(self, message: str = "The requested operation conflicts with current data.") -> None:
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
            message="The verification link is invalid or has expired. Request a new link and try again.",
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
            message="The password reset link is invalid or has expired. Request a new link and try again.",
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
            message="The staff invitation is invalid or has expired. Contact your administrator for a new invitation.",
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
            message="The email-change link is invalid or has expired. Request a new link and try again.",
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
def transaction_write(uow: "SqlAlchemyUnitOfWork", conflict_message: str) -> Iterator[None]:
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
def rollback_on_error(uow: "SqlAlchemyUnitOfWork") -> Iterator[None]:
    """Roll back failed writes without translating errors or committing."""
    try:
        yield
    except Exception:
        uow.rollback()
        raise
