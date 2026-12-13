"""Password hashing, verification and legacy PHP hash migration.

New credentials are stored with Argon2id. Existing PHP PASSWORD_BCRYPT and
PASSWORD_DEFAULT bcrypt hashes can be verified and upgraded after a successful
login. Legacy plaintext verification is disabled unless an operator explicitly
enables the temporary migration setting.
"""

from __future__ import annotations

import hmac
import importlib
import logging
from dataclasses import dataclass
from typing import Protocol

from argon2 import PasswordHasher
from argon2.exceptions import (
    InvalidHashError,
    VerificationError,
    VerifyMismatchError,
)
from argon2.low_level import Type

logger = logging.getLogger(__name__)

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128
MAX_LOGIN_PASSWORD_LENGTH = 1024


class PasswordPolicyError(ValueError):
    """Raised when a new password does not meet the application policy."""


@dataclass(frozen=True, slots=True)
class PasswordCheck:
    """Result of checking a credential, including an optional upgraded hash."""

    verified: bool
    replacement_hash: str | None = None
    needs_password_change: bool = False


class PasswordHasherProtocol(Protocol):
    def hash(self, password: str) -> str: ...

    def verify(self, password: str, encoded: str) -> bool: ...

    def check_needs_rehash(self, encoded: str) -> bool: ...


def default_password_hasher() -> PasswordHasher:
    return PasswordHasher(
        time_cost=3,
        memory_cost=65_536,
        parallelism=4,
        hash_len=32,
        salt_len=16,
        type=Type.ID,
    )


class PasswordManager:
    """Use Argon2id for new hashes and migrate supported legacy hashes."""

    def __init__(
        self,
        *,
        allow_legacy_plaintext: bool = False,
        hasher: PasswordHasherProtocol | None = None,
    ) -> None:
        self.allow_legacy_plaintext = allow_legacy_plaintext
        self.hasher = hasher or default_password_hasher()

    @staticmethod
    def validate_new_password(password: str) -> None:
        if not isinstance(password, str):
            raise PasswordPolicyError("Password must be a string.")
        if len(password) < MIN_PASSWORD_LENGTH:
            raise PasswordPolicyError(
                f"Password must contain at least {MIN_PASSWORD_LENGTH} characters."
            )
        if len(password) > MAX_PASSWORD_LENGTH:
            raise PasswordPolicyError(f"Password must not exceed {MAX_PASSWORD_LENGTH} characters.")
        if not password.strip():
            raise PasswordPolicyError("Password cannot contain only whitespace.")
        try:
            encoded_length = len(password.encode("utf-8"))
        except UnicodeEncodeError as exc:
            raise PasswordPolicyError("Password contains invalid Unicode characters.") from exc
        if encoded_length > MAX_PASSWORD_LENGTH * 4:
            raise PasswordPolicyError("Password is too long when encoded.")

    @staticmethod
    def _validate_login_input(password: str) -> bool:
        if (
            not isinstance(password, str)
            or not password
            or len(password) > MAX_LOGIN_PASSWORD_LENGTH
        ):
            return False
        try:
            return len(password.encode("utf-8")) <= MAX_LOGIN_PASSWORD_LENGTH * 4
        except UnicodeEncodeError:
            return False

    def hash_password(self, password: str) -> str:
        """Validate and hash a newly chosen password with Argon2id."""
        self.validate_new_password(password)
        return self._hash_unchecked(password)

    def _hash_unchecked(self, password: str) -> str:
        """Hash a verified legacy credential during algorithm migration.

        The normal new-password policy is deliberately not re-applied here:
        a successful legacy login should be able to upgrade its stored hash.
        Password-strength enforcement belongs to registration and password
        change/reset workflows.
        """
        return self.hasher.hash(password)

    def verify_and_update(self, password: str, encoded_hash: str) -> PasswordCheck:
        """Verify a stored Argon2id/PHP bcrypt hash and return a rehash if needed."""
        if not self._validate_login_input(password) or not isinstance(encoded_hash, str):
            return PasswordCheck(verified=False)

        if encoded_hash.startswith("$argon2id$"):
            try:
                verified = self.hasher.verify(encoded_hash, password)
            except (VerifyMismatchError, VerificationError, InvalidHashError, ValueError):
                return PasswordCheck(verified=False)
            if not verified:
                return PasswordCheck(verified=False)
            replacement = (
                self._hash_unchecked(password)
                if self.hasher.check_needs_rehash(encoded_hash)
                else None
            )
            return PasswordCheck(verified=True, replacement_hash=replacement)

        if encoded_hash.startswith(("$2y$", "$2b$", "$2a$")):
            try:
                password_bytes = password.encode("utf-8")
                # PHP's bcrypt implementation uses the 72-byte bcrypt input
                # limit. Reject overlong credentials rather than silently
                # authenticating a different value in the Python service.
                if len(password_bytes) > 72:
                    return PasswordCheck(verified=False)
                # PHP emits the $2y$ identifier; bcrypt's Python package uses
                # the equivalent $2b$ identifier for the same hash format.
                normalized_hash = (
                    "$2b$" + encoded_hash[4:] if encoded_hash.startswith("$2y$") else encoded_hash
                )
                bcrypt = importlib.import_module("bcrypt")
                verified = bcrypt.checkpw(password_bytes, normalized_hash.encode("ascii"))
            except (ValueError, TypeError, UnicodeEncodeError):
                return PasswordCheck(verified=False)
            except ImportError:
                logger.error(
                    "bcrypt dependency is unavailable; legacy PHP bcrypt login is disabled."
                )
                return PasswordCheck(verified=False)
            except Exception as exc:  # pragma: no cover - dependency/runtime guard
                if type(exc).__module__.startswith("bcrypt"):
                    logger.warning(
                        "Legacy bcrypt verification failed safely (%s)", type(exc).__name__
                    )
                    return PasswordCheck(verified=False)
                raise
            return PasswordCheck(
                verified=verified,
                replacement_hash=self._hash_unchecked(password) if verified else None,
            )

        if self.allow_legacy_plaintext:
            verified = hmac.compare_digest(password.encode("utf-8"), encoded_hash.encode("utf-8"))
            if verified:
                logger.warning(
                    "A legacy plaintext credential was upgraded after successful verification."
                )
                return PasswordCheck(
                    verified=True,
                    replacement_hash=self._hash_unchecked(password),
                    needs_password_change=True,
                )

        return PasswordCheck(verified=False)

    def burn_verification_time(self, password: str, dummy_hash: str) -> None:
        """Perform a password verification for unknown accounts to reduce timing leaks."""
        if not self._validate_login_input(password):
            password = "invalid-login-input"
        try:
            self.hasher.verify(dummy_hash, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError, ValueError):
            pass
