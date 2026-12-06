"""Super Admin staff provisioning and lifecycle operations."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.models.audit import AuditLog
from app.models.identity import StaffInvitation, User
from app.security.tokens import (
    generate_staff_invitation_token,
    hash_staff_invitation_token,
)
from app.security.passwords import PasswordManager
from app.services.auth_audit import add_auth_audit_event, persist_auth_audit_event
from app.security.permissions import Permission, ensure_role_has_permissions
from app.services.email_outbox import EmailOutboxService
from app.services.errors import (
    BusinessConflictError,
    InvalidStaffInvitationError,
    PermissionDeniedError,
    ResourceNotFoundError,
)

STAFF_ROLES = frozenset({"support", "inventory", "manager", "super_admin"})


@dataclass(frozen=True, slots=True)
class StaffPage:
    items: list[User]
    total: int
    page: int
    page_size: int


@dataclass(frozen=True, slots=True)
class StaffOperationResult:
    staff: User
    invitation_token: str | None = None


class StaffAdministrationService:
    """Manage staff accounts with least privilege, audit records and safe transactions.

    Every write operation takes a transaction-scoped PostgreSQL advisory lock before
    locking user rows. This serializes staff lifecycle changes and protects the
    invariant that at least one active Super Admin always remains.
    """

    def __init__(
        self,
        *,
        uow: SqlAlchemyUnitOfWork,
        passwords: PasswordManager,
        invitation_ttl: timedelta = timedelta(hours=48),
        email_outbox: EmailOutboxService | None = None,
    ) -> None:
        self.uow = uow
        self.passwords = passwords
        self.invitation_ttl = invitation_ttl
        self.email_outbox = email_outbox

    @staticmethod
    def _normalize_email(email: str) -> str:
        return email.strip().lower()

    @staticmethod
    def _normalize_username(username: str) -> str:
        return username.strip().lower()

    def _authorize_actor(self, actor_id: int, *, lock: bool) -> User:
        if lock:
            self.uow.users.lock_staff_administration()
            actor = self.uow.users.get_by_id_for_update(actor_id)
        else:
            actor = self.uow.users.get_active_by_id(actor_id)
        if actor is None or not actor.is_active:
            raise PermissionDeniedError()
        ensure_role_has_permissions(actor.role, Permission.TEAM_MANAGE)
        if actor.role != "super_admin":
            raise PermissionDeniedError()
        return actor

    @staticmethod
    def _require_staff_role(role: str) -> None:
        if role not in STAFF_ROLES:
            raise BusinessConflictError("Only staff roles can be assigned through staff administration.")

    def _audit(
        self,
        *,
        actor_id: int,
        action: str,
        staff: User,
        before: dict[str, object] | None,
        after: dict[str, object] | None,
        ip_address: str | None,
    ) -> None:
        self.uow.audit_logs.add(
            AuditLog(
                actor_user_id=actor_id,
                action=action,
                entity_type="user",
                entity_id=str(staff.id),
                before_data=before,
                after_data=after,
                ip_address=ip_address,
            )
        )

    def _issue_invitation(self, *, user: User, now: datetime) -> str:
        self.uow.staff_invitations.revoke_pending_for_user(
            user_id=user.id,
            revoked_at=now,
        )
        raw_token = generate_staff_invitation_token()
        self.uow.staff_invitations.add(
            StaffInvitation(
                user_id=user.id,
                token_hash=hash_staff_invitation_token(raw_token),
                expires_at=now + self.invitation_ttl,
            )
        )
        return raw_token

    def list_staff(
        self,
        *,
        actor_id: int,
        page: int = 1,
        page_size: int = 20,
        role: str | None = None,
        is_active: bool | None = None,
        search: str | None = None,
    ) -> StaffPage:
        self._authorize_actor(actor_id, lock=False)
        if not 1 <= page_size <= 100 or page < 1:
            raise ValueError("Invalid staff pagination values.")
        if role is not None:
            self._require_staff_role(role)
        items, total = self.uow.users.list_staff(
            offset=(page - 1) * page_size,
            limit=page_size,
            role=role,
            is_active=is_active,
            search=search,
        )
        return StaffPage(items=items, total=total, page=page, page_size=page_size)

    def create_staff(
        self,
        *,
        actor_id: int,
        full_name: str,
        username: str,
        email: str,
        phone: str | None,
        role: str,
        ip_address: str | None = None,
    ) -> StaffOperationResult:
        self._require_staff_role(role)
        normalized_email = self._normalize_email(email)
        normalized_username = self._normalize_username(username)
        now = datetime.now(UTC)
        try:
            # Verify the actor before expensive Argon2 work, then re-check and
            # lock the account after hashing so the critical section stays short.
            self._authorize_actor(actor_id, lock=False)
            unclaimed_password_hash = self.passwords.hash_password(secrets.token_urlsafe(48))
            self._authorize_actor(actor_id, lock=True)
            self.uow.users.lock_email_address(normalized_email)
            pending_email_change = self.uow.customer_email_change_requests.get_pending_by_email_for_update(
                email=normalized_email
            )
            if pending_email_change is not None:
                if pending_email_change.expires_at <= now:
                    self.uow.customer_email_change_requests.revoke_expired_for_email(
                        email=normalized_email, revoked_at=now
                    )
                else:
                    raise BusinessConflictError("The email address or username is already in use.")
            if (
                self.uow.users.get_by_email(normalized_email) is not None
                or self.uow.users.get_by_username(normalized_username) is not None
            ):
                raise BusinessConflictError("The email address or username is already in use.")

            # The account starts with an unknown random credential. The invitee
            # chooses the real password through the one-time invitation flow.
            staff = User(
                full_name=" ".join(full_name.split()),
                username=normalized_username,
                email=normalized_email,
                phone=phone.strip() if phone and phone.strip() else None,
                password_hash=unclaimed_password_hash,
                role=role,
                is_active=False,
                email_verified_at=None,
                created_at=now,
                updated_at=now,
            )
            self.uow.users.add(staff)
            self.uow.flush()
            invitation_token = self._issue_invitation(user=staff, now=now)
            self._audit(
                actor_id=actor_id,
                action="staff.created",
                staff=staff,
                before=None,
                after={
                    "full_name": staff.full_name,
                    "username": staff.username,
                    "email": staff.email,
                    "role": staff.role,
                    "is_active": staff.is_active,
                    "invitation_status": "pending",
                },
                ip_address=ip_address,
            )
            if self.email_outbox is not None and staff.email:
                self.email_outbox.enqueue(
                    self.uow,
                    template="staff_invitation",
                    recipient=staff.email,
                    token=invitation_token,
                    expires_at=now + self.invitation_ttl,
                )
            self.uow.commit()
            return StaffOperationResult(staff=staff, invitation_token=invitation_token)
        except BusinessConflictError:
            self.uow.rollback()
            raise
        except IntegrityError as exc:
            self.uow.rollback()
            constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if constraint in {"uq_users_email_lower", "uq_users_username_lower"}:
                raise BusinessConflictError(
                    "The email address or username is already in use."
                ) from None
            raise
        except Exception:
            self.uow.rollback()
            raise

    def update_staff_role(
        self,
        *,
        actor_id: int,
        staff_id: int,
        new_role: str,
        ip_address: str | None = None,
    ) -> StaffOperationResult:
        self._require_staff_role(new_role)
        if actor_id == staff_id:
            raise BusinessConflictError("You cannot change your own staff role.")
        now = datetime.now(UTC)
        try:
            self._authorize_actor(actor_id, lock=True)
            staff = self.uow.users.get_staff_by_id_for_update(staff_id)
            if staff is None:
                raise ResourceNotFoundError("Staff account")
            previous_role = staff.role
            if previous_role == new_role:
                self.uow.rollback()
                return StaffOperationResult(staff=staff)
            if staff.is_active and previous_role == "super_admin" and new_role != "super_admin":
                if self.uow.users.count_active_super_admins() <= 1:
                    raise BusinessConflictError("The last active Super Admin cannot be demoted.")

            staff.role = new_role
            staff.updated_at = now
            revoked_sessions = self.uow.user_sessions.revoke_all_active_for_user(
                user_id=staff.id,
                revoked_at=now,
            )
            self._audit(
                actor_id=actor_id,
                action="staff.role_changed",
                staff=staff,
                before={"role": previous_role},
                after={"role": new_role, "revoked_sessions": revoked_sessions},
                ip_address=ip_address,
            )
            self.uow.commit()
            return StaffOperationResult(staff=staff)
        except (BusinessConflictError, ResourceNotFoundError):
            self.uow.rollback()
            raise
        except Exception:
            self.uow.rollback()
            raise

    def set_staff_active(
        self,
        *,
        actor_id: int,
        staff_id: int,
        is_active: bool,
        ip_address: str | None = None,
    ) -> StaffOperationResult:
        if actor_id == staff_id and not is_active:
            raise BusinessConflictError("You cannot deactivate your own account.")
        now = datetime.now(UTC)
        try:
            self._authorize_actor(actor_id, lock=True)
            staff = self.uow.users.get_staff_by_id_for_update(staff_id)
            if staff is None:
                raise ResourceNotFoundError("Staff account")
            previous_active = staff.is_active

            if is_active and not previous_active:
                if self.uow.staff_invitations.has_pending_for_user(user_id=staff.id, now=now):
                    raise BusinessConflictError(
                        "This staff member must accept the pending invitation before activation."
                    )
                if self.uow.staff_invitations.has_invitation_history(user_id=staff.id) and staff.email_verified_at is None:
                    raise BusinessConflictError(
                        "This staff member must accept a new invitation before activation."
                    )

            if not is_active and not previous_active:
                revoked_invitations = self.uow.staff_invitations.revoke_pending_for_user(
                    user_id=staff.id, revoked_at=now
                )
                if revoked_invitations:
                    self._audit(
                        actor_id=actor_id,
                        action="staff.invitation_cancelled",
                        staff=staff,
                        before={"invitation_status": "pending"},
                        after={"invitation_status": "cancelled"},
                        ip_address=ip_address,
                    )
                    self.uow.commit()
                    return StaffOperationResult(staff=staff)
                self.uow.rollback()
                return StaffOperationResult(staff=staff)

            if previous_active == is_active:
                self.uow.rollback()
                return StaffOperationResult(staff=staff)

            if (
                previous_active
                and not is_active
                and staff.role == "super_admin"
                and self.uow.users.count_active_super_admins() <= 1
            ):
                raise BusinessConflictError("The last active Super Admin cannot be deactivated.")

            staff.is_active = is_active
            staff.updated_at = now
            revoked_sessions = 0
            revoked_invitations = 0
            if not is_active:
                revoked_sessions = self.uow.user_sessions.revoke_all_active_for_user(
                    user_id=staff.id,
                    revoked_at=now,
                )
                revoked_invitations = self.uow.staff_invitations.revoke_pending_for_user(
                    user_id=staff.id,
                    revoked_at=now,
                )
            self._audit(
                actor_id=actor_id,
                action="staff.activated" if is_active else "staff.deactivated",
                staff=staff,
                before={"is_active": previous_active},
                after={
                    "is_active": is_active,
                    "revoked_sessions": revoked_sessions,
                    "revoked_invitations": revoked_invitations,
                },
                ip_address=ip_address,
            )
            self.uow.commit()
            return StaffOperationResult(staff=staff)
        except (BusinessConflictError, ResourceNotFoundError):
            self.uow.rollback()
            raise
        except Exception:
            self.uow.rollback()
            raise

    def resend_invitation(
        self,
        *,
        actor_id: int,
        staff_id: int,
        ip_address: str | None = None,
    ) -> StaffOperationResult:
        now = datetime.now(UTC)
        try:
            self._authorize_actor(actor_id, lock=True)
            staff = self.uow.users.get_staff_by_id_for_update(staff_id)
            if staff is None:
                raise ResourceNotFoundError("Staff account")
            if staff.email_verified_at is not None:
                raise BusinessConflictError("This staff invitation has already been accepted.")
            if staff.is_active:
                raise BusinessConflictError("An active staff account does not require an invitation.")
            invitation_token = self._issue_invitation(user=staff, now=now)
            self._audit(
                actor_id=actor_id,
                action="staff.invitation_resent",
                staff=staff,
                before={"invitation_status": "pending_or_cancelled"},
                after={"invitation_status": "pending", "token_rotated": True},
                ip_address=ip_address,
            )
            if self.email_outbox is not None and staff.email:
                self.email_outbox.enqueue(
                    self.uow,
                    template="staff_invitation",
                    recipient=staff.email,
                    token=invitation_token,
                    expires_at=now + self.invitation_ttl,
                )
            self.uow.commit()
            return StaffOperationResult(staff=staff, invitation_token=invitation_token)
        except (BusinessConflictError, ResourceNotFoundError):
            self.uow.rollback()
            raise
        except Exception:
            self.uow.rollback()
            raise

    def accept_invitation(
        self,
        *,
        raw_token: str,
        new_password: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
        request_id: str | None = None,
    ) -> User:
        try:
            token_hash = hash_staff_invitation_token(raw_token)
        except ValueError as exc:
            persist_auth_audit_event(
                self.uow,
                action="auth.staff_invitation.failed",
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={"outcome": "failure", "reason": "invalid_or_expired_invitation", "request_id": request_id},
            )
            raise InvalidStaffInvitationError() from exc

        now = datetime.now(UTC)
        replacement_hash = self.passwords.hash_password(new_password)
        try:
            # Read only to discover the owner, then take the same global staff
            # lock and user -> invitation row locks used by admin operations.
            invitation_hint = self.uow.staff_invitations.get_by_hash(token_hash)
            if invitation_hint is None:
                raise InvalidStaffInvitationError()
            self.uow.users.lock_staff_administration()
            staff = self.uow.users.get_by_id_for_update(invitation_hint.user_id)
            if staff is None or staff.role not in STAFF_ROLES or staff.is_active:
                raise InvalidStaffInvitationError()
            invitation = self.uow.staff_invitations.get_by_hash_for_update(token_hash)
            if (
                invitation is None
                or invitation.user_id != staff.id
                or invitation.accepted_at is not None
                or invitation.revoked_at is not None
                or invitation.expires_at <= now
                or staff.email_verified_at is not None
            ):
                raise InvalidStaffInvitationError()

            invitation.accepted_at = now
            staff.password_hash = replacement_hash
            staff.email_verified_at = now
            staff.is_active = True
            staff.updated_at = now
            self.uow.staff_invitations.revoke_pending_for_user(
                user_id=staff.id,
                revoked_at=now,
            )
            revoked_sessions = self.uow.user_sessions.revoke_all_active_for_user(
                user_id=staff.id,
                revoked_at=now,
            )
            add_auth_audit_event(
                self.uow,
                action="auth.staff_invitation.accepted",
                actor_user_id=staff.id,
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={
                    "outcome": "success",
                    "actor_type": "staff",
                    "auth_method": "invitation",
                    "role": staff.role,
                    "request_id": request_id,
                },
            )
            self._audit(
                actor_id=staff.id,
                action="staff.invitation_accepted",
                staff=staff,
                before={"invitation_status": "pending", "is_active": False},
                after={
                    "invitation_status": "accepted",
                    "is_active": True,
                    "email_verified": True,
                    "revoked_sessions": revoked_sessions,
                },
                ip_address=ip_address,
            )
            self.uow.commit()
            return staff
        except InvalidStaffInvitationError:
            self.uow.rollback()
            persist_auth_audit_event(
                self.uow,
                action="auth.staff_invitation.failed",
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={"outcome": "failure", "reason": "invalid_or_expired_invitation", "request_id": request_id},
            )
            raise
        except Exception:
            self.uow.rollback()
            raise

