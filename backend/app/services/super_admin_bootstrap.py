"""Explicit, one-time bootstrap for the first Super Admin on a new database."""

from __future__ import annotations

import re
from datetime import UTC, datetime

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy.exc import IntegrityError

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.errors import BusinessConflictError
from app.models.audit import AuditLog
from app.models.identity import User
from app.security.passwords import PasswordManager


class SuperAdminBootstrapService:
    """Create the first Super Admin only when no Super Admin account exists."""

    def __init__(self, *, uow: SqlAlchemyUnitOfWork, passwords: PasswordManager) -> None:
        self.uow = uow
        self.passwords = passwords

    def bootstrap(self, *, full_name: str, username: str, email: str, password: str) -> User:
        normalized_name = " ".join(full_name.split())
        normalized_username = username.strip().lower()
        try:
            normalized_email = str(TypeAdapter(EmailStr).validate_python(email.strip().lower()))
        except ValidationError as exc:
            raise ValueError(
                "A valid email address is required for the first Super Admin."
            ) from exc
        if not normalized_name or len(normalized_name) > 150:
            raise ValueError("Full name must contain between 1 and 150 characters.")
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,63}", normalized_username):
            raise ValueError(
                "Username must contain 3-64 letters, digits, dots, underscores or hyphens."
            )

        now = datetime.now(UTC)
        try:
            self.uow.users.lock_staff_administration()
            self.uow.users.lock_email_address(normalized_email)
            if self.uow.users.count_super_admins() > 0:
                raise BusinessConflictError(
                    "A Super Admin account already exists; first-admin bootstrap is disabled."
                )
            pending_email_change = (
                self.uow.customer_email_change_requests.get_pending_by_email_for_update(
                    email=normalized_email
                )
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

            user = User(
                full_name=normalized_name,
                username=normalized_username,
                email=normalized_email,
                password_hash=self.passwords.hash_password(password),
                role="super_admin",
                is_active=True,
                email_verified_at=now,
                created_at=now,
                updated_at=now,
            )
            self.uow.users.add(user)
            self.uow.flush()
            self.uow.audit_logs.add(
                AuditLog(
                    actor_user_id=None,
                    action="staff.super_admin_bootstrapped",
                    entity_type="user",
                    entity_id=str(user.id),
                    before_data=None,
                    after_data={
                        "username": user.username,
                        "email": user.email,
                        "role": user.role,
                        "is_active": user.is_active,
                        "bootstrap": "one_time_operator_command",
                    },
                )
            )
            self.uow.commit()
            return user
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
