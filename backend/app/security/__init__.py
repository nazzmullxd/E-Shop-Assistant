"""Security primitives for credentials, tokens and authorization policy."""

from app.security.passwords import PasswordManager, PasswordPolicyError
from app.security.permissions import (
    Permission,
    ensure_resource_owner,
    permissions_for_role,
    role_has_permission,
)
from app.security.tokens import (
    AccessTokenClaims,
    InvalidAccessTokenError,
    IssuedAccessToken,
    IssuedRefreshToken,
    TokenConfigurationError,
    TokenService,
    hash_refresh_token,
    verify_refresh_token,
)

__all__ = [
    "AccessTokenClaims",
    "InvalidAccessTokenError",
    "IssuedAccessToken",
    "IssuedRefreshToken",
    "PasswordManager",
    "PasswordPolicyError",
    "Permission",
    "TokenConfigurationError",
    "TokenService",
    "ensure_resource_owner",
    "hash_refresh_token",
    "permissions_for_role",
    "role_has_permission",
    "verify_refresh_token",
]
