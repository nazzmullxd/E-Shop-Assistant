"""Application-level exception types and safe HTTP error handlers."""

from __future__ import annotations

import logging
from typing import Any
from collections.abc import Mapping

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


def _customer_private_headers(request: Request) -> dict[str, str]:
    """Prevent caching of customer-account error responses as well as successes.

    A 404 may be heuristically cached by intermediaries unless explicitly
    controlled. Keep customer identity, address and validation errors private.
    """
    path = request.url.path
    if (path == "/api/v1/customers/me" or path.startswith("/api/v1/customers/me/")
            or path.startswith("/api/v1/admin/catalog/")
            or path.startswith("/api/v1/admin/orders/")
            or path == "/api/v1/admin/orders"
            or path.startswith("/api/v1/media/product-images/")):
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
        headers={**exc.headers, **_customer_private_headers(request)},
    )


async def http_error_handler(
    request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    message = exc.detail if isinstance(exc.detail, str) else "The request could not be completed."
    details = None if isinstance(exc.detail, str) else exc.detail
    return JSONResponse(
        status_code=exc.status_code,
        headers={**(exc.headers or {}), **_customer_private_headers(request)},
        content=jsonable_encoder(
            _error_payload(
                code="HTTP_ERROR",
                message=message,
                details=details,
                request_id=_request_id(request),
            )
        ),
    )


async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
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
        headers=_customer_private_headers(request),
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
        headers=_customer_private_headers(request),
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
        headers=_customer_private_headers(request),
        content=_error_payload(
            code=code,
            message=message,
            request_id=request_id,
        ),
    )
