"""Access JWT and opaque token primitives.

Access tokens are short-lived signed JWTs. Refresh tokens are high-entropy
opaque values; only their SHA-256 hashes should be persisted in user_sessions.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import jwt
from app.core.config import Settings

ALLOWED_ROLES = frozenset({"customer", "support", "inventory", "manager", "super_admin"})
OPAQUE_TOKEN_MIN_LENGTH = 32
OPAQUE_TOKEN_MAX_LENGTH = 512


class TokenError(ValueError):
    """Base class for safe token-related errors."""


class TokenConfigurationError(TokenError):
    """Raised when token signing cannot be configured securely."""


class InvalidAccessTokenError(TokenError):
    """Raised when an access token is invalid, expired or malformed."""


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    user_id: int
    role: str
    session_id: int
    token_id: str
    issued_at: datetime
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class IssuedAccessToken:
    token: str
    token_type: str
    expires_in: int
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class IssuedRefreshToken:
    """Raw refresh token is returned once; persist only ``token_hash``."""

    token: str
    token_hash: str
    expires_at: datetime


def _generate_opaque_token(prefix: str) -> str:
    return f"{prefix}_{secrets.token_urlsafe(48)}"


def _hash_opaque_token(raw_token: str, purpose: str, *, type_error: str | None = None) -> str:
    """Validate opaque token input and hash it without changing its stored digest."""
    if not isinstance(raw_token, str):
        raise ValueError(type_error or f"{purpose} token must be a string.")
    if not OPAQUE_TOKEN_MIN_LENGTH <= len(raw_token) <= OPAQUE_TOKEN_MAX_LENGTH:
        raise ValueError(f"{purpose} token has an invalid length.")
    try:
        encoded = raw_token.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError(f"{purpose} token is malformed.") from exc
    return hashlib.sha256(encoded).hexdigest()


def hash_refresh_token(raw_token: str) -> str:
    return _hash_opaque_token(raw_token, "Refresh")


def generate_email_verification_token() -> str:
    return _generate_opaque_token("ev")


def hash_email_verification_token(raw_token: str) -> str:
    return _hash_opaque_token(raw_token, "Verification")


def generate_password_reset_token() -> str:
    return _generate_opaque_token("pr")


def hash_password_reset_token(raw_token: str) -> str:
    return _hash_opaque_token(raw_token, "Password reset")


def generate_staff_invitation_token() -> str:
    return _generate_opaque_token("si")


def hash_staff_invitation_token(raw_token: str) -> str:
    return _hash_opaque_token(raw_token, "Staff invitation")


def generate_customer_email_change_token() -> str:
    return _generate_opaque_token("ec")


def hash_customer_email_change_token(raw_token: str) -> str:
    return _hash_opaque_token(raw_token, "Email-change", type_error="Email-change token has an invalid length.")


def verify_refresh_token(raw_token: str, stored_hash: str) -> bool:
    """Compare a presented refresh token with its persisted hash safely."""
    if not isinstance(stored_hash, str) or len(stored_hash.strip()) != 64:
        return False
    try:
        candidate = hash_refresh_token(raw_token)
    except ValueError:
        return False
    return hmac.compare_digest(candidate, stored_hash.strip().lower())


class TokenService:
    """Create and validate access JWTs and generate opaque refresh tokens."""

    def __init__(self, settings: Settings) -> None:
        self._secret = settings.auth_jwt_secret_key.get_secret_value()
        self._algorithm = settings.auth_jwt_algorithm
        self._issuer = settings.auth_jwt_issuer.strip()
        self._audience = settings.auth_jwt_audience.strip()
        self._access_ttl = timedelta(minutes=settings.auth_access_token_minutes)
        self._refresh_ttl = timedelta(days=settings.auth_refresh_token_days)

        if len(self._secret.encode("utf-8")) < 32:
            raise TokenConfigurationError(
                "AUTH_JWT_SECRET_KEY must contain at least 32 bytes before tokens can be issued."
            )
        if self._algorithm != "HS256":
            raise TokenConfigurationError("Only the HS256 signing algorithm is supported.")
        if not self._issuer or not self._audience:
            raise TokenConfigurationError("JWT issuer and audience must be configured.")

    @property
    def access_token_lifetime_seconds(self) -> int:
        return int(self._access_ttl.total_seconds())

    @property
    def refresh_token_lifetime(self) -> timedelta:
        return self._refresh_ttl

    def issue_access_token(
        self,
        *,
        user_id: int,
        role: str,
        session_id: int,
        now: datetime | None = None,
    ) -> IssuedAccessToken:
        """Issue a signed bearer token bound to a persisted user session."""
        if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
            raise ValueError("user_id must be a positive integer.")
        if isinstance(session_id, bool) or not isinstance(session_id, int) or session_id <= 0:
            raise ValueError("session_id must be a positive integer.")
        if role not in ALLOWED_ROLES:
            raise ValueError("role is not a recognized application role.")

        issued_at = now or datetime.now(UTC)
        if issued_at.tzinfo is None or issued_at.utcoffset() is None:
            raise ValueError("now must be timezone-aware.")
        issued_at = issued_at.astimezone(UTC)
        expires_at = issued_at + self._access_ttl
        issued_timestamp = int(issued_at.timestamp())
        expires_timestamp = int(expires_at.timestamp())
        token_id = str(uuid4())

        payload: dict[str, Any] = {
            "iss": self._issuer,
            "aud": self._audience,
            "sub": str(user_id),
            "sid": str(session_id),
            "role": role,
            "jti": token_id,
            "token_use": "access",
            "iat": issued_timestamp,
            "nbf": issued_timestamp,
            "exp": expires_timestamp,
        }
        encoded = jwt.encode(payload, self._secret, algorithm=self._algorithm)
        return IssuedAccessToken(
            token=encoded,
            token_type="bearer",
            expires_in=self.access_token_lifetime_seconds,
            expires_at=datetime.fromtimestamp(expires_timestamp, tz=UTC),
        )

    def decode_access_token(self, encoded_token: str) -> AccessTokenClaims:
        """Verify signature, algorithm, issuer, audience, expiry and claim types."""
        if not isinstance(encoded_token, str) or not encoded_token or len(encoded_token) > 8192:
            raise InvalidAccessTokenError("Access token is invalid.")
        try:
            payload = jwt.decode(
                encoded_token,
                self._secret,
                algorithms=[self._algorithm],
                issuer=self._issuer,
                audience=self._audience,
                options={
                    "require": [
                        "iss", "aud", "sub", "sid", "role", "jti",
                        "token_use", "iat", "nbf", "exp",
                    ]
                },
            )
        except jwt.InvalidTokenError as exc:
            raise InvalidAccessTokenError("Access token is invalid or expired.") from exc

        try:
            if payload.get("token_use") != "access":
                raise ValueError("Unexpected token purpose.")
            subject = payload["sub"]
            session_subject = payload["sid"]
            role = payload["role"]
            token_id = payload["jti"]
            if not isinstance(subject, str) or not subject.isdecimal():
                raise ValueError("Invalid subject claim.")
            if not isinstance(session_subject, str) or not session_subject.isdecimal():
                raise ValueError("Invalid session claim.")
            if not isinstance(role, str) or not isinstance(token_id, str):
                raise ValueError("Invalid role or token identifier claim.")
            user_id = int(subject)
            session_id = int(session_subject)
            issued_value = payload["iat"]
            expires_value = payload["exp"]
            if (
                isinstance(issued_value, bool)
                or not isinstance(issued_value, int)
                or isinstance(expires_value, bool)
                or not isinstance(expires_value, int)
            ):
                raise ValueError("Invalid timestamp claims.")
            issued_timestamp = issued_value
            expires_timestamp = expires_value
            if user_id <= 0 or session_id <= 0:
                raise ValueError("Invalid subject or session identifier.")
            if role not in ALLOWED_ROLES:
                raise ValueError("Unknown role.")
            if not isinstance(token_id, str) or not token_id:
                raise ValueError("Missing token identifier.")
            if expires_timestamp <= issued_timestamp:
                raise ValueError("Invalid token lifetime.")
            return AccessTokenClaims(
                user_id=user_id,
                role=role,
                session_id=session_id,
                token_id=token_id,
                issued_at=datetime.fromtimestamp(issued_timestamp, tz=UTC),
                expires_at=datetime.fromtimestamp(expires_timestamp, tz=UTC),
            )
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise InvalidAccessTokenError("Access token claims are invalid.") from exc

    def generate_refresh_token(self, *, now: datetime | None = None) -> IssuedRefreshToken:
        """Generate a one-time opaque refresh token and its persistence hash."""
        issued_at = now or datetime.now(UTC)
        if issued_at.tzinfo is None or issued_at.utcoffset() is None:
            raise ValueError("now must be timezone-aware.")
        issued_at = issued_at.astimezone(UTC)
        raw_token = _generate_opaque_token("rt")
        return IssuedRefreshToken(
            token=raw_token,
            token_hash=hash_refresh_token(raw_token),
            expires_at=issued_at + self._refresh_ttl,
        )
