"""Customer registration, verification and password-recovery use cases."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.errors import (
    InvalidEmailVerificationTokenError,
    InvalidPasswordResetTokenError,
    rollback_on_error,
)
from app.models.identity import EmailVerificationToken, PasswordResetToken, User
from app.security.passwords import PasswordManager
from app.security.tokens import (
    generate_email_verification_token,
    generate_password_reset_token,
    hash_email_verification_token,
    hash_password_reset_token,
)
from app.services.auth_audit import add_auth_audit_event, persist_auth_audit_event
from app.services.email_outbox import EmailOutboxService


@dataclass(frozen=True, slots=True)
class RegistrationResult:
    """Internal result; the raw token is never serialized into an API response."""

    email: str
    verification_token: str | None
    account_created: bool


class CustomerRegistrationService:
    """Create customer-only accounts and verify email addresses transactionally."""

    def __init__(
        self,
        *,
        uow: SqlAlchemyUnitOfWork,
        passwords: PasswordManager,
        verification_ttl: timedelta = timedelta(hours=24),
        email_outbox: EmailOutboxService,
    ) -> None:
        self.uow = uow
        self.passwords = passwords
        self.verification_ttl = verification_ttl
        self.email_outbox = email_outbox

    @staticmethod
    def normalize_email(email: str) -> str:
        return email.strip().lower()

    @staticmethod
    def _can_verify(user: User) -> bool:
        return user.role == "customer" and user.is_active and user.email_verified_at is None

    def _issue_token(self, user: User, *, now: datetime) -> str:
        self.uow.email_verification_tokens.invalidate_active_for_user(
            user_id=user.id,
            used_at=now,
        )
        raw_token = generate_email_verification_token()
        self.uow.email_verification_tokens.add(
            EmailVerificationToken(
                user_id=user.id,
                token_hash=hash_email_verification_token(raw_token),
                expires_at=now + self.verification_ttl,
            )
        )
        return raw_token

    def _stage_verification(
        self,
        user_id: int,
        email: str,
        token: str,
        now: datetime,
        *,
        action: str,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> None:
        add_auth_audit_event(
            self.uow,
            action=f"auth.email_verification.{action}",
            actor_user_id=user_id,
            ip_address=ip_address,
            user_agent=user_agent,
            metadata={"outcome": "success", "actor_type": "customer", "request_id": request_id},
        )
        self.email_outbox.enqueue(
            self.uow,
            template="email_verification",
            recipient=email,
            token=token,
            expires_at=now + self.verification_ttl,
        )

    def register(
        self,
        *,
        full_name: str,
        email: str,
        password: str,
        phone: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
        request_id: str | None = None,
    ) -> RegistrationResult:
        """Create a customer or safely reissue verification for an unverified one.

        The public response is deliberately generic for both new and existing
        email addresses. Public registration can never select a staff role.
        """
        normalized_email = self.normalize_email(email)
        now = datetime.now(UTC)
        try:
            self.uow.users.lock_email_address(normalized_email)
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
                    self.uow.rollback()
                    return RegistrationResult(normalized_email, None, False)

            existing = self.uow.users.get_by_email(normalized_email)
            if existing is not None:
                token = None
                if self._can_verify(existing):
                    # Do not let an unrelated caller trigger a fresh verification
                    # link for an unverified address using an arbitrary password.
                    credential = self.passwords.verify_and_update(password, existing.password_hash)
                    if credential.verified:
                        if credential.replacement_hash:
                            existing.password_hash = credential.replacement_hash
                        token = self._issue_token(existing, now=now)
                if token:
                    self._stage_verification(
                        existing.id,
                        normalized_email,
                        token,
                        now,
                        action="resent",
                        ip_address=ip_address,
                        user_agent=user_agent,
                        request_id=request_id,
                    )
                    self.uow.commit()
                return RegistrationResult(normalized_email, token, False)

            user = User(
                full_name=" ".join(full_name.split()),
                username=None,
                email=normalized_email,
                phone=phone.strip() if phone and phone.strip() else None,
                password_hash=self.passwords.hash_password(password),
                role="customer",
                is_active=True,
                email_verified_at=None,
            )
            self.uow.users.add(user)
            self.uow.flush()
            token = self._issue_token(user, now=now)
            add_auth_audit_event(
                self.uow,
                action="auth.customer.registered",
                actor_user_id=user.id,
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={
                    "outcome": "success",
                    "actor_type": "customer",
                    "role": "customer",
                    "request_id": request_id,
                },
            )
            self._stage_verification(
                user.id,
                normalized_email,
                token,
                now,
                action="issued",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
            )
            self.uow.commit()
            return RegistrationResult(normalized_email, token, True)
        except IntegrityError as exc:
            self.uow.rollback()
            # Suppress only the expected concurrent normalized-email race.
            # Other integrity failures must remain visible to the sanitized DB handler.
            constraint_name = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if constraint_name != "uq_users_email_lower":
                raise
            return RegistrationResult(normalized_email, None, False)
        except Exception:
            self.uow.rollback()
            raise

    def resend_verification(
        self,
        *,
        email: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
        request_id: str | None = None,
    ) -> RegistrationResult:
        """Reissue a verification token without revealing account existence."""
        normalized_email = self.normalize_email(email)
        now = datetime.now(UTC)
        with rollback_on_error(self.uow):
            user = self.uow.users.get_by_email(normalized_email)
            token = self._issue_token(user, now=now) if user and self._can_verify(user) else None
            if token and user is not None:
                self._stage_verification(
                    user.id,
                    normalized_email,
                    token,
                    now,
                    action="resent",
                    ip_address=ip_address,
                    user_agent=user_agent,
                    request_id=request_id,
                )
                self.uow.commit()
            return RegistrationResult(normalized_email, token, False)

    def verify_email(
        self,
        *,
        raw_token: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
        request_id: str | None = None,
    ) -> None:
        """Consume a valid one-time token and mark its customer email verified."""
        try:
            token_hash = hash_email_verification_token(raw_token)
        except ValueError as exc:
            persist_auth_audit_event(
                self.uow,
                action="auth.email_verification.failed",
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={
                    "outcome": "failure",
                    "reason": "invalid_or_expired_token",
                    "request_id": request_id,
                },
            )
            raise InvalidEmailVerificationTokenError() from exc

        now = datetime.now(UTC)
        try:
            token = self.uow.email_verification_tokens.get_by_hash_for_update(token_hash)
            if token is None or token.used_at is not None or token.expires_at <= now:
                raise InvalidEmailVerificationTokenError()
            user = self.uow.users.get(token.user_id)
            if user is None or user.role != "customer" or not user.is_active:
                raise InvalidEmailVerificationTokenError()

            token.used_at = now
            if user.email_verified_at is None:
                user.email_verified_at = now
            self.uow.email_verification_tokens.invalidate_active_for_user(
                user_id=user.id,
                used_at=now,
                exclude_token_id=token.id,
            )
            add_auth_audit_event(
                self.uow,
                action="auth.email_verification.succeeded",
                actor_user_id=user.id,
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={
                    "outcome": "success",
                    "actor_type": "customer",
                    "role": user.role,
                    "request_id": request_id,
                },
            )
            self.uow.commit()
        except InvalidEmailVerificationTokenError:
            self.uow.rollback()
            persist_auth_audit_event(
                self.uow,
                action="auth.email_verification.failed",
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={
                    "outcome": "failure",
                    "reason": "invalid_or_expired_token",
                    "request_id": request_id,
                },
            )
            raise
        except Exception:
            self.uow.rollback()
            raise


@dataclass(frozen=True, slots=True)
class PasswordResetRequestResult:
    """Internal request result; raw tokens are only passed to the email sender."""

    email: str
    reset_token: str | None


@dataclass(frozen=True, slots=True)
class PasswordResetCompleted:
    """Non-secret result used to send a post-reset security notification."""

    email: str
    revoked_sessions: int


class PasswordRecoveryService:
    """Issue one-time reset links and atomically replace credentials/revoke sessions."""

    def __init__(
        self,
        *,
        uow: SqlAlchemyUnitOfWork,
        passwords: PasswordManager,
        reset_ttl: timedelta = timedelta(minutes=30),
        email_outbox: EmailOutboxService,
    ) -> None:
        self.uow = uow
        self.passwords = passwords
        self.reset_ttl = reset_ttl
        self.email_outbox = email_outbox

    @staticmethod
    def normalize_email(email: str) -> str:
        return email.strip().lower()

    def request_reset(
        self,
        *,
        email: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
        request_id: str | None = None,
    ) -> PasswordResetRequestResult:
        """Issue a reset token for an eligible account without revealing account state."""
        normalized_email = self.normalize_email(email)
        now = datetime.now(UTC)
        raw_token = generate_password_reset_token()
        token_hash = hash_password_reset_token(raw_token)

        with rollback_on_error(self.uow):
            # Lock the account before invalidating old tokens. Reset completion uses
            # the same user-first lock order to serialize concurrent reset attempts.
            user = self.uow.users.get_by_email_for_update(normalized_email)
            if user is None or not user.is_active or not user.email:
                # Close the read transaction in the same way as an eligible request.
                # The public response remains identical for every account state.
                self.uow.commit()
                return PasswordResetRequestResult(normalized_email, None)

            self.uow.password_reset_tokens.invalidate_active_for_user(
                user_id=user.id,
                used_at=now,
            )
            self.uow.password_reset_tokens.add(
                PasswordResetToken(
                    user_id=user.id,
                    token_hash=token_hash,
                    expires_at=now + self.reset_ttl,
                )
            )
            add_auth_audit_event(
                self.uow,
                action="auth.password_reset.requested",
                actor_user_id=user.id,
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={"outcome": "success", "request_id": request_id},
            )
            self.email_outbox.enqueue(
                self.uow,
                template="password_reset",
                recipient=normalized_email,
                token=raw_token,
                expires_at=now + self.reset_ttl,
            )
            self.uow.commit()
            return PasswordResetRequestResult(normalized_email, raw_token)

    def reset_password(
        self,
        *,
        raw_token: str,
        new_password: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
        request_id: str | None = None,
    ) -> PasswordResetCompleted:
        """Consume a valid token, replace the password and revoke every active session."""
        try:
            token_hash = hash_password_reset_token(raw_token)
        except ValueError as exc:
            persist_auth_audit_event(
                self.uow,
                action="auth.password_reset.failed",
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={
                    "outcome": "failure",
                    "reason": "invalid_or_expired_token",
                    "request_id": request_id,
                },
            )
            raise InvalidPasswordResetTokenError() from exc

        # Hash before acquiring row locks. This keeps the expensive Argon2id work
        # outside the critical section while ensuring invalid-token attempts pay
        # the same password-hashing cost as valid ones.
        replacement_hash = self.passwords.hash_password(new_password)

        try:
            token_hint = self.uow.password_reset_tokens.get_by_hash(token_hash)
            if token_hint is None:
                raise InvalidPasswordResetTokenError()

            # Always acquire locks in user -> token order. Forgot-password requests
            # follow the same order, preventing two simultaneous reset flows for
            # one account from deadlocking while invalidating sibling tokens.
            user = self.uow.users.get_by_id_for_update(token_hint.user_id)
            if user is None or not user.is_active:
                raise InvalidPasswordResetTokenError()

            token = self.uow.password_reset_tokens.get_by_hash_for_update(token_hash)
            now = datetime.now(UTC)
            if (
                token is None
                or token.user_id != user.id
                or token.used_at is not None
                or token.expires_at <= now
            ):
                raise InvalidPasswordResetTokenError()

            token.used_at = now
            user.password_hash = replacement_hash
            user.updated_at = now
            self.uow.password_reset_tokens.invalidate_active_for_user(
                user_id=user.id,
                used_at=now,
            )
            revoked_sessions = self.uow.user_sessions.revoke_all_active_for_user(
                user_id=user.id,
                revoked_at=now,
            )
            add_auth_audit_event(
                self.uow,
                action="auth.password_reset.completed",
                actor_user_id=user.id,
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={
                    "outcome": "success",
                    "revoked_session_count": revoked_sessions,
                    "request_id": request_id,
                },
            )
            if user.email:
                self.email_outbox.enqueue(
                    self.uow, template="password_changed", recipient=user.email, token=None
                )
            self.uow.commit()
            return PasswordResetCompleted(
                email=user.email or "",
                revoked_sessions=revoked_sessions,
            )
        except InvalidPasswordResetTokenError:
            self.uow.rollback()
            persist_auth_audit_event(
                self.uow,
                action="auth.password_reset.failed",
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={
                    "outcome": "failure",
                    "reason": "invalid_or_expired_token",
                    "request_id": request_id,
                },
            )
            raise
        except Exception:
            self.uow.rollback()
            raise
