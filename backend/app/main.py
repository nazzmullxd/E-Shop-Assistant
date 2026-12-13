"""FastAPI application factory and ASGI entry point."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.router import api_v1_router
from app.config import Settings, get_settings
from app.db.session import dispose_engine
from app.errors import (
    AppError,
    app_error_handler,
    database_error_handler,
    http_error_handler,
    private_response_headers,
    unhandled_error_handler,
    validation_error_handler,
)
from app.middleware.request_id import RequestIDMiddleware


def configure_logging(level: str = "INFO") -> None:
    """Configure concise console logging without duplicating existing handlers."""
    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    if not root_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter(
                fmt="%(asctime)s %(levelname)s %(name)s - %(message)s",
                datefmt="%Y-%m-%dT%H:%M:%S",
            )
        )
        root_logger.addHandler(handler)

    logging.getLogger("sqlalchemy.engine").setLevel("WARNING")


@asynccontextmanager
async def application_lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Release database connection resources when the API process shuts down."""
    try:
        yield
    finally:
        dispose_engine()


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application; injectable settings keep tests deterministic."""
    active_settings = settings or get_settings()
    configure_logging(active_settings.log_level)

    application = FastAPI(
        title=active_settings.app_name,
        version="0.1.0",
        description="SmartStock AI-powered shopping, customer support, and management API.",
        lifespan=application_lifespan,
        debug=active_settings.app_debug,
        docs_url="/docs" if active_settings.docs_enabled else None,
        redoc_url="/redoc" if active_settings.docs_enabled else None,
        openapi_url="/openapi.json" if active_settings.docs_enabled else None,
    )
    application.state.settings = active_settings

    application.add_middleware(RequestIDMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID", "Idempotency-Key"],
        expose_headers=["X-Request-ID", "Idempotent-Replayed"],
    )

    application.add_exception_handler(AppError, app_error_handler)
    application.add_exception_handler(StarletteHTTPException, http_error_handler)
    application.add_exception_handler(RequestValidationError, validation_error_handler)
    application.add_exception_handler(SQLAlchemyError, database_error_handler)
    application.add_exception_handler(Exception, unhandled_error_handler)

    @application.middleware("http")
    async def protect_private_business_cache(request, call_next):
        # Error and validation responses must also be private; endpoint-only
        # headers are insufficient when dependencies reject requests early.
        response = await call_next(request)
        response.headers.update(private_response_headers(request))
        return response

    application.include_router(api_v1_router, prefix=active_settings.api_v1_prefix)

    @application.get("/", tags=["System"], include_in_schema=False)
    def service_root() -> dict[str, str]:
        return {"service": active_settings.app_name, "status": "running"}

    return application


app = create_app()
