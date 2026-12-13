"""Persisted access-session validation, history and revocation use cases."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.errors import AuthenticationRequiredError, ResourceNotFoundError, rollback_on_error
from app.models.identity import User, UserSession
from app.security.tokens import (
    AccessTokenClaims,
    InvalidAccessTokenError,
    TokenService,
    hash_refresh_token,
)
from app.services.auth_audit import add_auth_audit_event

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class AuthenticatedPrincipal:
    """A user authenticated by both a signed token and a live database session."""

    user: User
    session: UserSession
    claims: AccessTokenClaims


@dataclass(frozen=True, slots=True)
class SessionRevocationResult:
    """Non-sensitive summary of a session revocation operation."""

    revoked_count: int


@dataclass(frozen=True, slots=True)
class SessionHistoryPage:
    """A bounded page of one account's own persisted sessions."""

    items: list[UserSession]
    total: int
    page: int
    page_size: int


class SessionService:
    """Validate access tokens against PostgreSQL and manage owned sessions."""

    def __init__(self, *, uow: SqlAlchemyUnitOfWork, tokens: TokenService) -> None:
        self.uow = uow
        self.tokens = tokens

    def authenticate_access_token(
        self,
        *,
        encoded_token: str,
        now: datetime | None = None,
    ) -> AuthenticatedPrincipal:
        """Require a valid JWT, active persisted session and active user.

        The database role is authoritative. A role change invalidates access
        tokens carrying the previous role snapshot. ``last_used_at`` is updated
        at most once every five minutes to provide useful session-history data
        without writing on every single API request.
        """
        current_time = now or datetime.now(UTC)
        if current_time.tzinfo is None or current_time.utcoffset() is None:
            raise ValueError("now must be timezone-aware.")
        current_time = current_time.astimezone(UTC)

        try:
            claims = self.tokens.decode_access_token(encoded_token)
        except InvalidAccessTokenError:
            raise AuthenticationRequiredError() from None

        context = self.uow.user_sessions.get_access_context(
            user_id=claims.user_id,
            session_id=claims.session_id,
        )
        if context is None:
            raise AuthenticationRequiredError()

        session, user = context
        if session.revoked_at is not None:
            raise AuthenticationRequiredError()

        if session.expires_at <= current_time:
            self._revoke_session(session, current_time, reason="expired")
            raise AuthenticationRequiredError()

        if not user.is_active:
            self._revoke_session(session, current_time, reason="inactive_user")
            raise AuthenticationRequiredError()

        if user.role != claims.role:
            logger.info(
                "Access token rejected after role change (user_id=%s, session_id=%s)",
                user.id,
                session.id,
            )
            raise AuthenticationRequiredError()

        if hasattr(session, "last_used_at"):
            last_used_at = session.last_used_at
            if last_used_at is None or last_used_at <= current_time - timedelta(minutes=5):
                session.last_used_at = current_time
                self.uow.commit()

        return AuthenticatedPrincipal(user=user, session=session, claims=claims)

    def list_sessions(
        self,
        *,
        user_id: int,
        page: int = 1,
        page_size: int = 20,
        status_filter: str = "all",
        now: datetime | None = None,
    ) -> SessionHistoryPage:
        """List current and historical sessions for the authenticated account only."""
        if page < 1 or not 1 <= page_size <= 100:
            raise ValueError("Invalid session-history pagination values.")
        if status_filter not in {"all", "active", "revoked", "expired"}:
            raise ValueError("Unsupported session status filter.")
        current_time = now or datetime.now(UTC)
        items, total = self.uow.user_sessions.list_for_user(
            user_id=user_id,
            offset=(page - 1) * page_size,
            limit=page_size,
            status_filter=status_filter,
            now=current_time,
        )
        return SessionHistoryPage(items=items, total=total, page=page, page_size=page_size)

    def revoke_session(
        self,
        *,
        user_id: int,
        session_id: int,
        ip_address: str | None = None,
        user_agent: str | None = None,
        request_id: str | None = None,
        now: datetime | None = None,
    ) -> SessionRevocationResult:
        """Revoke one session only if it belongs to the authenticated account."""
        current_time = now or datetime.now(UTC)
        with rollback_on_error(self.uow):
            session = self.uow.user_sessions.get_owned_by_id_for_update(
                user_id=user_id,
                session_id=session_id,
            )
            if session is None:
                raise ResourceNotFoundError("Session")
            if session.revoked_at is not None:
                self.uow.rollback()
                return SessionRevocationResult(revoked_count=0)
            session.revoked_at = current_time
            add_auth_audit_event(
                self.uow,
                action="auth.session.revoked",
                actor_user_id=user_id,
                session_id=session.id,
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={
                    "outcome": "success",
                    "reason": "user_initiated",
                    "request_id": request_id,
                },
            )
            self.uow.commit()
            return SessionRevocationResult(revoked_count=1)

    def revoke_other_sessions(
        self,
        *,
        user_id: int,
        current_session_id: int,
        ip_address: str | None = None,
        user_agent: str | None = None,
        request_id: str | None = None,
        now: datetime | None = None,
    ) -> SessionRevocationResult:
        """Revoke every other active session while retaining the current one."""
        current_time = now or datetime.now(UTC)
        with rollback_on_error(self.uow):
            revoked_count = self.uow.user_sessions.revoke_other_active_for_user(
                user_id=user_id,
                current_session_id=current_session_id,
                revoked_at=current_time,
            )
            add_auth_audit_event(
                self.uow,
                action="auth.sessions.other_sessions_revoked",
                actor_user_id=user_id,
                session_id=current_session_id,
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={
                    "outcome": "success",
                    "revoked_session_count": revoked_count,
                    "request_id": request_id,
                },
            )
            self.uow.commit()
            return SessionRevocationResult(revoked_count=revoked_count)

    def logout_by_refresh_token(
        self,
        *,
        raw_refresh_token: str | None,
        ip_address: str | None = None,
        user_agent: str | None = None,
        request_id: str | None = None,
        now: datetime | None = None,
    ) -> SessionRevocationResult:
        """Revoke the session represented by the browser's refresh cookie.

        A consumed token from the same session history may still revoke that
        session, making logout reliable if refresh rotation and logout race.
        Invalid/missing tokens are intentionally a successful no-op at HTTP.
        """
        current_time = now or datetime.now(UTC)
        if current_time.tzinfo is None or current_time.utcoffset() is None:
            raise ValueError("now must be timezone-aware.")
        current_time = current_time.astimezone(UTC)

        try:
            token_hash = hash_refresh_token(raw_refresh_token or "")
        except ValueError:
            self.uow.rollback()
            return SessionRevocationResult(revoked_count=0)

        with rollback_on_error(self.uow):
            session = self.uow.user_sessions.get_by_token_hash_for_update(token_hash)
            if session is None:
                history = self.uow.session_refresh_tokens.get_by_hash_for_update(token_hash)
                # Do not let an expired historical secret revoke a newer session.
                if history is not None and history.expires_at > current_time:
                    session = self.uow.user_sessions.get_by_id_for_update(history.session_id)

            if session is None or session.revoked_at is not None:
                self.uow.rollback()
                return SessionRevocationResult(revoked_count=0)

            session.revoked_at = current_time
            add_auth_audit_event(
                self.uow,
                action="auth.logout.succeeded",
                actor_user_id=session.user_id,
                session_id=session.id,
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={
                    "outcome": "success",
                    "auth_method": "refresh_cookie",
                    "request_id": request_id,
                },
            )
            self.uow.commit()
            logger.info(
                "User session revoked by logout (user_id=%s, session_id=%s)",
                session.user_id,
                session.id,
            )
            return SessionRevocationResult(revoked_count=1)

    def logout_all_sessions(
        self,
        *,
        user_id: int,
        current_session_id: int | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
        request_id: str | None = None,
        now: datetime | None = None,
    ) -> SessionRevocationResult:
        """Revoke every non-revoked session for one authenticated user."""
        current_time = now or datetime.now(UTC)
        if current_time.tzinfo is None or current_time.utcoffset() is None:
            raise ValueError("now must be timezone-aware.")
        current_time = current_time.astimezone(UTC)

        with rollback_on_error(self.uow):
            revoked_count = self.uow.user_sessions.revoke_all_active_for_user(
                user_id=user_id,
                revoked_at=current_time,
            )
            add_auth_audit_event(
                self.uow,
                action="auth.sessions.all_revoked",
                actor_user_id=user_id,
                session_id=current_session_id,
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={
                    "outcome": "success",
                    "revoked_session_count": revoked_count,
                    "request_id": request_id,
                },
            )
            self.uow.commit()
            logger.info(
                "All user sessions revoked (user_id=%s, revoked_count=%s)",
                user_id,
                revoked_count,
            )
            return SessionRevocationResult(revoked_count=revoked_count)

    def _revoke_session(self, session: UserSession, now: datetime, *, reason: str) -> None:
        """Persist revocation before rejecting a stale access token."""
        with rollback_on_error(self.uow):
            session.revoked_at = now
            add_auth_audit_event(
                self.uow,
                action="auth.session.revoked_by_validation",
                actor_user_id=session.user_id,
                session_id=session.id,
                metadata={"outcome": "success", "reason": reason},
            )
            self.uow.commit()
            logger.info(
                "User session revoked during access validation "
                "(user_id=%s, session_id=%s, reason=%s)",
                session.user_id,
                session.id,
                reason,
            )
