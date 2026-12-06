"""Credential validation, login and refresh-token rotation use cases."""

from __future__ import annotations
import secrets
import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from datetime import UTC, datetime
from typing import Literal
from app.models.identity import User, UserSession, UserSessionRefreshToken
from app.repositories.identity import UserRepository
from app.security.passwords import PasswordManager, default_password_hasher
from app.services.errors import (
    AuthenticationFailedError,
    EmailNotVerifiedError,
    InvalidRefreshTokenError,
)
from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.security.tokens import (
    IssuedAccessToken,
    IssuedRefreshToken,
    TokenService,
    hash_refresh_token,
)
from app.services.auth_audit import add_auth_audit_event, persist_auth_audit_event


@lru_cache(maxsize=1)
def _dummy_password_hash() -> str:
    """Lazily create a process-local dummy Argon2 hash for unknown users."""
    return default_password_hasher().hash(secrets.token_urlsafe(32))


@dataclass(frozen=True, slots=True)
class CredentialResult:
    user: User
    password_hash_upgraded: bool = False
    legacy_password_change_recommended: bool = False


class AuthenticationService:
    """Validate credentials without exposing account existence or status."""

    def __init__(
        self,
        *,
        users: UserRepository,
        passwords: PasswordManager,
        commit: Callable[[], None],
    ) -> None:
        self.users = users
        self.passwords = passwords
        self.commit = commit

    def authenticate(
        self,
        *,
        identifier: str,
        password: str,
        allowed_roles: set[str] | None = None,
        identifier_field: Literal["any", "email", "username"] = "any",
        commit_on_upgrade: bool = True,
    ) -> CredentialResult:
        normalized_identifier = identifier.strip().lower() if isinstance(identifier, str) else ""
        maximum_length = 254 if identifier_field != "username" else 100
        if not normalized_identifier or len(normalized_identifier) > maximum_length:
            self.passwords.burn_verification_time(password, _dummy_password_hash())
            raise AuthenticationFailedError()

        if identifier_field == "email":
            user = self.users.get_by_email(normalized_identifier)
        elif identifier_field == "username":
            user = self.users.get_by_username(normalized_identifier)
        elif identifier_field == "any":
            user = self.users.get_by_login_identifier(normalized_identifier)
        else:  # Defensive guard for untyped callers.
            self.passwords.burn_verification_time(password, _dummy_password_hash())
            raise AuthenticationFailedError()
        if user is None:
            self.passwords.burn_verification_time(password, _dummy_password_hash())
            raise AuthenticationFailedError()

        password_check = self.passwords.verify_and_update(password, user.password_hash)
        if not password_check.verified or not user.is_active:
            raise AuthenticationFailedError()
        if allowed_roles is not None and user.role not in allowed_roles:
            raise AuthenticationFailedError()

        upgraded = password_check.replacement_hash is not None
        if upgraded:
            user.password_hash = password_check.replacement_hash
            user.updated_at = datetime.now(UTC)
            # Credential migration is a single-row write. The Unit of Work
            # owns the transaction boundary; repositories never commit.
            if commit_on_upgrade:
                self.commit()

        return CredentialResult(
            user=user,
            password_hash_upgraded=upgraded,
            legacy_password_change_recommended=password_check.needs_password_change,
        )


STAFF_ROLES = frozenset({"support", "inventory", "manager", "super_admin"})


@dataclass(frozen=True, slots=True)
class LoginResult:
    """Successful login data; the refresh token is returned only to set a cookie."""

    user: User
    access_token: IssuedAccessToken
    refresh_token: IssuedRefreshToken
    password_change_recommended: bool


class LoginService:
    """Authenticate an actor and persist one refresh-token-backed session."""

    def __init__(
        self,
        *,
        uow: SqlAlchemyUnitOfWork,
        authentication: AuthenticationService,
        tokens: TokenService,
        require_verified_customer_email: bool = False,
    ) -> None:
        self.uow = uow
        self.authentication = authentication
        self.tokens = tokens
        self.require_verified_customer_email = require_verified_customer_email

    def customer_login(
        self,
        *,
        email: str,
        password: str,
        user_agent: str | None = None,
        ip_address: str | None = None,
        request_id: str | None = None,
    ) -> LoginResult:
        return self._login(
            identifier=email,
            identifier_field="email",
            allowed_roles={"customer"},
            password=password,
            user_agent=user_agent,
            ip_address=ip_address,
            request_id=request_id,
        )

    def staff_login(
        self,
        *,
        username: str,
        password: str,
        user_agent: str | None = None,
        ip_address: str | None = None,
        request_id: str | None = None,
    ) -> LoginResult:
        return self._login(
            identifier=username,
            identifier_field="username",
            allowed_roles=set(STAFF_ROLES),
            password=password,
            user_agent=user_agent,
            ip_address=ip_address,
            request_id=request_id,
        )

    def _login(
        self,
        *,
        identifier: str,
        identifier_field: Literal["email", "username"],
        allowed_roles: set[str],
        password: str,
        user_agent: str | None,
        ip_address: str | None,
        request_id: str | None,
    ) -> LoginResult:
        """Keep password rehash, session insert, audit and token issuance atomic."""
        credentials = None
        try:
            credentials = self.authentication.authenticate(
                identifier=identifier,
                password=password,
                allowed_roles=allowed_roles,
                identifier_field=identifier_field,
                commit_on_upgrade=False,
            )
            if (
                identifier_field == "email"
                and self.require_verified_customer_email
                and credentials.user.email_verified_at is None
            ):
                raise EmailNotVerifiedError()
            refresh = self.tokens.generate_refresh_token()
            session = UserSession(
                user_id=credentials.user.id,
                refresh_token_hash=refresh.token_hash,
                expires_at=refresh.expires_at,
                user_agent=user_agent[:512] if user_agent else None,
                ip_address=ip_address,
                last_used_at=datetime.now(UTC),
            )
            self.uow.user_sessions.add(session)
            self.uow.flush()
            self.uow.session_refresh_tokens.add(
                UserSessionRefreshToken(
                    session_id=session.id,
                    token_hash=refresh.token_hash,
                    expires_at=refresh.expires_at,
                )
            )

            access = self.tokens.issue_access_token(
                user_id=credentials.user.id,
                role=credentials.user.role,
                session_id=session.id,
            )
            add_auth_audit_event(
                self.uow,
                action="auth.login.succeeded",
                actor_user_id=credentials.user.id,
                session_id=session.id,
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={
                    "outcome": "success",
                    "auth_method": "password",
                    "actor_type": "customer" if identifier_field == "email" else "staff",
                    "role": credentials.user.role,
                    "request_id": request_id,
                },
            )
            self.uow.commit()
            return LoginResult(
                user=credentials.user,
                access_token=access,
                refresh_token=refresh,
                password_change_recommended=credentials.legacy_password_change_recommended,
            )
        except Exception as exc:
            self.uow.rollback()
            if isinstance(exc, (AuthenticationFailedError, EmailNotVerifiedError)):
                actor = getattr(credentials, "user", None)
                persist_auth_audit_event(
                    self.uow,
                    action="auth.login.failed",
                    actor_user_id=getattr(actor, "id", None),
                    ip_address=ip_address,
                    user_agent=user_agent,
                    metadata={
                        "outcome": "failure",
                        "auth_method": "password",
                        "actor_type": "customer" if identifier_field == "email" else "staff",
                        "role": getattr(actor, "role", None),
                        "reason": (
                            "email_not_verified"
                            if isinstance(exc, EmailNotVerifiedError)
                            else "credentials_rejected"
                        ),
                        "request_id": request_id,
                    },
                )
            raise


logger = logging.getLogger("app.services.refresh")


@dataclass(frozen=True, slots=True)
class RefreshResult:
    user: User
    access_token: IssuedAccessToken
    refresh_token: IssuedRefreshToken


class RefreshService:
    """Rotate one-time refresh tokens while serializing requests per session."""

    def __init__(self, *, uow: SqlAlchemyUnitOfWork, tokens: TokenService) -> None:
        self.uow = uow
        self.tokens = tokens

    def refresh(
        self,
        *,
        raw_refresh_token: str | None,
        ip_address: str | None = None,
        user_agent: str | None = None,
        request_id: str | None = None,
        now: datetime | None = None,
    ) -> RefreshResult:
        """Validate and rotate a refresh token in one database transaction.

        A previously consumed token is treated as a replay. The owning session
        is revoked and the client receives the same generic 401 as any other
        invalid refresh token.
        """
        current_time = now or datetime.now(UTC)
        audit_actor_id: int | None = None
        audit_session_id: int | None = None
        if current_time.tzinfo is None or current_time.utcoffset() is None:
            raise ValueError("now must be timezone-aware.")
        current_time = current_time.astimezone(UTC)

        try:
            try:
                presented_hash = hash_refresh_token(raw_refresh_token or "")
            except ValueError:
                raise InvalidRefreshTokenError() from None

            # Lock the session first. Concurrent requests presenting the same
            # token serialize here; the second request then observes its token
            # in history as consumed and triggers replay revocation.
            session = self.uow.user_sessions.get_by_token_hash_for_update(presented_hash)
            if session is not None:
                audit_actor_id = session.user_id
                audit_session_id = session.id
            if session is None:
                history = self.uow.session_refresh_tokens.get_by_hash_for_update(presented_hash)
                if history is not None and history.consumed_at is not None:
                    # A consumed token is evidence of replay only while that
                    # individual token is still within its own validity window.
                    # Expired historical tokens are rejected without allowing
                    # them to force-log-out a later, valid session rotation.
                    if history.expires_at > current_time:
                        replay_session = self.uow.user_sessions.get_by_id_for_update(history.session_id)
                        if replay_session is not None:
                            audit_actor_id = replay_session.user_id
                            audit_session_id = replay_session.id
                        if replay_session is not None and replay_session.revoked_at is None:
                            replay_session.revoked_at = current_time
                            self.uow.commit()
                            logger.warning(
                                "Refresh-token reuse detected; session revoked (session_id=%s, user_id=%s)",
                                replay_session.id,
                                replay_session.user_id,
                            )
                    raise InvalidRefreshTokenError()

                # A non-consumed history row that is no longer the current
                # session token indicates inconsistent state. Fail closed.
                if history is not None:
                    inconsistent_session = self.uow.user_sessions.get_by_id_for_update(history.session_id)
                    if inconsistent_session is not None:
                        audit_actor_id = inconsistent_session.user_id
                        audit_session_id = inconsistent_session.id
                    if inconsistent_session is not None and inconsistent_session.revoked_at is None:
                        inconsistent_session.revoked_at = current_time
                        self.uow.commit()
                        logger.error(
                            "Refresh-token history mismatch; session revoked (session_id=%s)",
                            inconsistent_session.id,
                        )
                raise InvalidRefreshTokenError()

            if session.revoked_at is not None:
                raise InvalidRefreshTokenError()

            if session.expires_at <= current_time:
                session.revoked_at = current_time
                self.uow.commit()
                raise InvalidRefreshTokenError()

            user = self.uow.users.get_active_by_id(session.user_id)
            if user is None:
                session.revoked_at = current_time
                self.uow.commit()
                raise InvalidRefreshTokenError()

            current_history = self.uow.session_refresh_tokens.get_by_hash_for_update(presented_hash)
            if (
                current_history is None
                or current_history.session_id != session.id
                or current_history.consumed_at is not None
                or current_history.expires_at <= current_time
            ):
                session.revoked_at = current_time
                self.uow.commit()
                logger.error(
                    "Current refresh-token history mismatch; session revoked (session_id=%s)",
                    session.id,
                )
                raise InvalidRefreshTokenError()

            replacement = self.tokens.generate_refresh_token(now=current_time)
            current_history.consumed_at = current_time
            self.uow.session_refresh_tokens.add(
                UserSessionRefreshToken(
                    session_id=session.id,
                    token_hash=replacement.token_hash,
                    expires_at=replacement.expires_at,
                )
            )
            session.refresh_token_hash = replacement.token_hash
            session.expires_at = replacement.expires_at
            session.last_used_at = current_time

            access = self.tokens.issue_access_token(
                user_id=user.id,
                role=user.role,
                session_id=session.id,
                now=current_time,
            )
            add_auth_audit_event(
                self.uow,
                action="auth.refresh.succeeded",
                actor_user_id=user.id,
                session_id=session.id,
                ip_address=ip_address,
                user_agent=user_agent or getattr(session, "user_agent", None),
                metadata={
                    "outcome": "success",
                    "auth_method": "refresh_token",
                    "role": user.role,
                    "request_id": request_id,
                },
            )
            self.uow.flush()
            self.uow.commit()
            return RefreshResult(user=user, access_token=access, refresh_token=replacement)
        except InvalidRefreshTokenError:
            if not self.uow.committed:
                self.uow.rollback()
            persist_auth_audit_event(
                self.uow,
                action="auth.refresh.failed",
                actor_user_id=audit_actor_id,
                session_id=audit_session_id,
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={
                    "outcome": "failure",
                    "auth_method": "refresh_token",
                    "reason": "invalid_or_replayed_token",
                    "request_id": request_id,
                },
            )
            raise
        except Exception:
            self.uow.rollback()
            raise
