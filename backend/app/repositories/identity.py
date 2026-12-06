"""User and persisted-session repositories."""

from __future__ import annotations

from datetime import datetime
from typing import TypeVar

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from app.models.identity import (
    EmailVerificationToken,
    CustomerEmailChangeRequest,
    PasswordResetToken,
    User,
    UserSession,
    UserSessionRefreshToken,
    StaffInvitation,
)
from app.repositories.base import BaseRepository


TokenModel = TypeVar("TokenModel", PasswordResetToken, EmailVerificationToken,
                     StaffInvitation, CustomerEmailChangeRequest, UserSessionRefreshToken)


def _token_by_hash(session: Session, model: type[TokenModel], token_hash: str, *,
                   lock: bool = False, refresh: bool = False) -> TokenModel | None:
    statement = select(model).where(model.token_hash == token_hash)
    if lock:
        statement = statement.with_for_update()
    if refresh:
        statement = statement.execution_options(populate_existing=True)
    return session.scalar(statement)


def _invalidate_tokens(session: Session, model: type[PasswordResetToken] | type[EmailVerificationToken], *,
                       user_id: int, used_at: datetime, exclude_token_id: int | None = None) -> int:
    statement = update(model).where(model.user_id == user_id, model.used_at.is_(None))
    if exclude_token_id is not None:
        statement = statement.where(model.id != exclude_token_id)
    result = session.execute(statement.values(used_at=used_at).execution_options(synchronize_session=False))
    return int(result.rowcount or 0)


class UserRepository(BaseRepository[User]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, User)

    def get_by_email(self, email: str) -> User | None:
        normalized = email.strip().lower()
        statement = select(User).where(func.lower(func.btrim(User.email)) == normalized)
        return self.session.scalar(statement)

    def lock_email_address(self, email: str) -> None:
        """Serialize writes that claim the same normalized email across tables.

        User.email has a database unique index, while pending email-change
        reservations live in a separate table. A transaction-scoped advisory
        lock lets registration, staff provisioning and email changes coordinate
        before either side checks/claims the address.
        """
        normalized = email.strip().lower()
        self.session.execute(
            select(func.pg_advisory_xact_lock(func.hashtextextended(normalized, 0)))
        )

    def get_by_username(self, username: str) -> User | None:
        normalized = username.strip().lower()
        statement = select(User).where(func.lower(func.btrim(User.username)) == normalized)
        return self.session.scalar(statement)

    def get_by_login_identifier(self, identifier: str) -> User | None:
        """Resolve a normalized email or username only when it is unambiguous."""
        normalized = identifier.strip().lower()
        statement = (
            select(User)
            .where(
                or_(
                    func.lower(func.btrim(User.email)) == normalized,
                    func.lower(func.btrim(User.username)) == normalized,
                )
            )
            .limit(2)
        )
        matches = list(self.session.scalars(statement).all())
        return matches[0] if len(matches) == 1 else None

    def get_active_by_id(self, user_id: int) -> User | None:
        statement = select(User).where(User.id == user_id, User.is_active.is_(True))
        return self.session.scalar(statement)

    def get_active_customer_by_id(self, user_id: int) -> User | None:
        """Return an active customer account by its own user identifier.

        Staff accounts are deliberately excluded even when the identifier is
        valid. Customer-owned API use cases must use this query rather than a
        generic user lookup.
        """
        return self.session.scalar(self._active_customer_statement(user_id))

    @staticmethod
    def _active_customer_statement(user_id: int):
        return select(User).where(
            User.id == user_id, User.role == "customer", User.is_active.is_(True),
        )

    def get_active_customer_by_id_for_update(self, user_id: int) -> User | None:
        """Lock the authenticated customer's row before applying profile changes."""
        return self.session.scalar(self._active_customer_statement(user_id)
                                   .with_for_update().execution_options(populate_existing=True))

    def get_by_email_for_update(self, email: str) -> User | None:
        normalized = email.strip().lower()
        statement = (
            select(User)
            .where(func.lower(func.btrim(User.email)) == normalized)
            .with_for_update()
        )
        return self.session.scalar(statement)

    def get_by_id_for_update(self, user_id: int) -> User | None:
        statement = (
            select(User)
            .where(User.id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return self.session.scalar(statement)

    def get_staff_by_id_for_update(self, user_id: int) -> User | None:
        """Lock and refresh a staff account; customer accounts are never staff targets."""
        statement = (
            select(User)
            .where(
                User.id == user_id,
                User.role.in_(("support", "inventory", "manager", "super_admin")),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return self.session.scalar(statement)

    def lock_staff_administration(self) -> None:
        """Serialize staff-role/status changes and last-super-admin checks.

        This transaction-scoped PostgreSQL advisory lock is acquired by every
        staff-administration write use case before it locks user rows. It avoids
        races where two administrators could concurrently remove the final active
        Super Admin.
        """
        self.session.execute(select(func.pg_advisory_xact_lock(2_026_111_809)))

    def count_active_super_admins(self) -> int:
        statement = select(func.count()).select_from(User).where(
            User.role == "super_admin", User.is_active.is_(True)
        )
        return int(self.session.scalar(statement) or 0)

    def count_super_admins(self) -> int:
        statement = select(func.count()).select_from(User).where(User.role == "super_admin")
        return int(self.session.scalar(statement) or 0)

    def list_staff(
        self,
        *,
        offset: int = 0,
        limit: int = 20,
        role: str | None = None,
        is_active: bool | None = None,
        search: str | None = None,
    ) -> tuple[list[User], int]:
        """Return a bounded staff page and total count using the same filters."""
        filters = [User.role.in_(("support", "inventory", "manager", "super_admin"))]
        if role is not None:
            filters.append(User.role == role)
        if is_active is not None:
            filters.append(User.is_active.is_(is_active))
        if search:
            term = search.strip()
            if term:
                pattern = f"%{term}%"
                filters.append(
                    or_(
                        User.full_name.ilike(pattern),
                        User.username.ilike(pattern),
                        User.email.ilike(pattern),
                    )
                )
        return self._filtered_page(and_(*filters), offset=offset, limit=limit,
                                   order_by=(User.created_at.desc(), User.id.desc()))


class PasswordResetTokenRepository(BaseRepository[PasswordResetToken]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, PasswordResetToken)

    def get_by_hash(self, token_hash: str) -> PasswordResetToken | None:
        return _token_by_hash(self.session, PasswordResetToken, token_hash)

    def get_by_hash_for_update(self, token_hash: str) -> PasswordResetToken | None:
        return _token_by_hash(self.session, PasswordResetToken, token_hash, lock=True)

    def invalidate_active_for_user(self, *, user_id: int, used_at: datetime) -> int:
        return _invalidate_tokens(self.session, PasswordResetToken, user_id=user_id, used_at=used_at)


class UserSessionRepository(BaseRepository[UserSession]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, UserSession)

    def get_by_token_hash_for_update(self, token_hash: str) -> UserSession | None:
        """Lock the owning session before rotating its current refresh token."""
        statement = (
            select(UserSession)
            .where(UserSession.refresh_token_hash == token_hash)
            .with_for_update()
        )
        return self.session.scalar(statement)

    def get_by_id_for_update(self, session_id: int) -> UserSession | None:
        statement = select(UserSession).where(UserSession.id == session_id).with_for_update()
        return self.session.scalar(statement)

    def get_access_context(
        self, *, user_id: int, session_id: int
    ) -> tuple[UserSession, User] | None:
        """Load the session and its user for a protected access-token request."""
        statement = (
            select(UserSession, User)
            .join(User, User.id == UserSession.user_id)
            .where(UserSession.id == session_id, UserSession.user_id == user_id)
        )
        row = self.session.execute(statement).one_or_none()
        if row is None:
            return None
        return row[0], row[1]

    def list_for_user(
        self,
        *,
        user_id: int,
        offset: int = 0,
        limit: int = 20,
        status_filter: str = "all",
        now: datetime,
    ) -> tuple[list[UserSession], int]:
        """List only sessions owned by one user, including optional history filters."""
        filters = [UserSession.user_id == user_id]
        if status_filter == "active":
            filters.extend([UserSession.revoked_at.is_(None), UserSession.expires_at > now])
        elif status_filter == "revoked":
            filters.append(UserSession.revoked_at.is_not(None))
        elif status_filter == "expired":
            filters.extend([UserSession.revoked_at.is_(None), UserSession.expires_at <= now])
        elif status_filter != "all":
            raise ValueError("Unsupported session status filter.")

        return self._filtered_page(and_(*filters), offset=offset, limit=limit,
                                   order_by=(UserSession.created_at.desc(), UserSession.id.desc()))

    def get_owned_by_id_for_update(self, *, user_id: int, session_id: int) -> UserSession | None:
        """Lock a session only when it belongs to the requesting account."""
        statement = (
            select(UserSession)
            .where(UserSession.id == session_id, UserSession.user_id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return self.session.scalar(statement)

    def revoke_other_active_for_user(
        self,
        *,
        user_id: int,
        current_session_id: int,
        revoked_at: datetime,
    ) -> int:
        """Revoke non-expired sessions except the current authenticated session."""
        statement = (
            update(UserSession)
            .where(
                UserSession.user_id == user_id,
                UserSession.id != current_session_id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > revoked_at,
            )
            .values(revoked_at=revoked_at)
            .execution_options(synchronize_session=False)
        )
        result = self.session.execute(statement)
        return int(result.rowcount or 0)

    def revoke_all_active_for_user(self, *, user_id: int, revoked_at: datetime) -> int:
        """Revoke all sessions for a user in one database statement."""
        statement = (
            update(UserSession)
            .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=revoked_at)
            .execution_options(synchronize_session=False)
        )
        result = self.session.execute(statement)
        return int(result.rowcount or 0)


class UserSessionRefreshTokenRepository(BaseRepository[UserSessionRefreshToken]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, UserSessionRefreshToken)

    def get_by_hash_for_update(self, token_hash: str) -> UserSessionRefreshToken | None:
        return _token_by_hash(self.session, UserSessionRefreshToken, token_hash, lock=True)


class EmailVerificationTokenRepository(BaseRepository[EmailVerificationToken]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, EmailVerificationToken)

    def get_by_hash(self, token_hash: str) -> EmailVerificationToken | None:
        return _token_by_hash(self.session, EmailVerificationToken, token_hash)

    def get_by_hash_for_update(self, token_hash: str) -> EmailVerificationToken | None:
        return _token_by_hash(self.session, EmailVerificationToken, token_hash, lock=True)

    def invalidate_active_for_user(
        self, *, user_id: int, used_at: datetime, exclude_token_id: int | None = None
    ) -> int:
        return _invalidate_tokens(self.session, EmailVerificationToken, user_id=user_id,
                                  used_at=used_at, exclude_token_id=exclude_token_id)


class StaffInvitationRepository(BaseRepository[StaffInvitation]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, StaffInvitation)

    def get_by_hash(self, token_hash: str) -> StaffInvitation | None:
        return _token_by_hash(self.session, StaffInvitation, token_hash)

    def get_by_hash_for_update(self, token_hash: str) -> StaffInvitation | None:
        return _token_by_hash(self.session, StaffInvitation, token_hash, lock=True, refresh=True)

    def revoke_pending_for_user(self, *, user_id: int, revoked_at: datetime) -> int:
        statement = update(StaffInvitation).where(
            StaffInvitation.user_id == user_id,
            StaffInvitation.accepted_at.is_(None),
            StaffInvitation.revoked_at.is_(None),
        )
        result = self.session.execute(
            statement.values(revoked_at=revoked_at).execution_options(synchronize_session=False)
        )
        return int(result.rowcount or 0)

    def has_pending_for_user(self, *, user_id: int, now: datetime) -> bool:
        statement = (
            select(StaffInvitation.id)
            .where(
                StaffInvitation.user_id == user_id,
                StaffInvitation.accepted_at.is_(None),
                StaffInvitation.revoked_at.is_(None),
                StaffInvitation.expires_at > now,
            )
            .limit(1)
        )
        return self.session.scalar(statement) is not None

    def has_invitation_history(self, *, user_id: int) -> bool:
        statement = select(StaffInvitation.id).where(StaffInvitation.user_id == user_id).limit(1)
        return self.session.scalar(statement) is not None


class CustomerEmailChangeRequestRepository(BaseRepository[CustomerEmailChangeRequest]):
    """Persistence operations for one-time customer email-change requests."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, CustomerEmailChangeRequest)

    def get_by_hash(self, token_hash: str) -> CustomerEmailChangeRequest | None:
        return _token_by_hash(self.session, CustomerEmailChangeRequest, token_hash)

    def get_by_hash_for_update(self, token_hash: str) -> CustomerEmailChangeRequest | None:
        return _token_by_hash(self.session, CustomerEmailChangeRequest, token_hash, lock=True, refresh=True)

    def get_pending_by_email_for_update(
        self, *, email: str
    ) -> CustomerEmailChangeRequest | None:
        normalized = email.strip().lower()
        statement = (
            select(CustomerEmailChangeRequest)
            .where(
                func.lower(func.btrim(CustomerEmailChangeRequest.requested_email)) == normalized,
                CustomerEmailChangeRequest.consumed_at.is_(None),
                CustomerEmailChangeRequest.revoked_at.is_(None),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return self.session.scalar(statement)

    def revoke_expired_for_email(self, *, email: str, revoked_at: datetime) -> int:
        normalized = email.strip().lower()
        statement = update(CustomerEmailChangeRequest).where(
            func.lower(func.btrim(CustomerEmailChangeRequest.requested_email)) == normalized,
            CustomerEmailChangeRequest.consumed_at.is_(None),
            CustomerEmailChangeRequest.revoked_at.is_(None),
            CustomerEmailChangeRequest.expires_at <= revoked_at,
        )
        result = self.session.execute(
            statement.values(revoked_at=revoked_at).execution_options(synchronize_session=False)
        )
        return int(result.rowcount or 0)

    def revoke_pending_for_user(
        self, *, user_id: int, revoked_at: datetime, exclude_request_id: int | None = None
    ) -> int:
        statement = update(CustomerEmailChangeRequest).where(
            CustomerEmailChangeRequest.user_id == user_id,
            CustomerEmailChangeRequest.consumed_at.is_(None),
            CustomerEmailChangeRequest.revoked_at.is_(None),
        )
        if exclude_request_id is not None:
            statement = statement.where(CustomerEmailChangeRequest.id != exclude_request_id)
        result = self.session.execute(
            statement.values(revoked_at=revoked_at).execution_options(synchronize_session=False)
        )
        return int(result.rowcount or 0)
