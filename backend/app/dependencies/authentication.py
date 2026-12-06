"""FastAPI dependencies for validating persisted bearer sessions."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.dependencies.services import get_session_service
from app.services.errors import AuthenticationRequiredError
from app.services.sessions import AuthenticatedPrincipal, SessionService

_bearer_scheme = HTTPBearer(auto_error=False, scheme_name="BearerAuth")


def get_current_principal(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    service: Annotated[SessionService, Depends(get_session_service)],
) -> AuthenticatedPrincipal:
    """Validate JWT signature and the corresponding live PostgreSQL session."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        return service.authenticate_access_token(encoded_token=credentials.credentials)
    except AuthenticationRequiredError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication is required or the session is no longer active.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
