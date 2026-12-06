"""Reusable permission dependencies for protected FastAPI endpoints."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends

from app.dependencies.authentication import get_current_principal
from app.security.permissions import Permission, ensure_role_has_any_permission, ensure_role_has_permissions
from app.services.sessions import AuthenticatedPrincipal


PrincipalDependency = Annotated[AuthenticatedPrincipal, Depends(get_current_principal)]


def require_permissions(*permissions: Permission | str) -> Callable[..., AuthenticatedPrincipal]:
    """Require every listed permission and return the authenticated principal."""
    if not permissions:
        raise ValueError("require_permissions needs at least one permission.")

    def dependency(principal: PrincipalDependency) -> AuthenticatedPrincipal:
        ensure_role_has_permissions(principal.user.role, *permissions)
        return principal

    dependency.__name__ = "require_permissions_" + "_".join(
        str(permission).replace(".", "_") for permission in permissions
    )
    return dependency


def require_any_permission(*permissions: Permission | str) -> Callable[..., AuthenticatedPrincipal]:
    """Require at least one listed permission and return the authenticated principal."""
    if not permissions:
        raise ValueError("require_any_permission needs at least one permission.")

    def dependency(principal: PrincipalDependency) -> AuthenticatedPrincipal:
        ensure_role_has_any_permission(principal.user.role, *permissions)
        return principal

    dependency.__name__ = "require_any_permission_" + "_".join(
        str(permission).replace(".", "_") for permission in permissions
    )
    return dependency
