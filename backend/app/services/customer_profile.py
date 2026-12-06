"""Customer-owned profile and verified email-change use cases."""

from __future__ import annotations
import re
from datetime import UTC, datetime, timedelta
from typing import Mapping
from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.models.audit import AuditLog
from app.models.identity import User, CustomerEmailChangeRequest
from app.repositories.identity import UserRepository
from app.security.permissions import Permission, ensure_role_has_permissions
from app.services.errors import (
    rollback_on_error,
    ResourceNotFoundError,
    AuthenticationFailedError,
    CustomerEmailChangeDeliveryUnavailableError,
    InvalidCustomerEmailChangeTokenError,
)
from app.services.sessions import AuthenticatedPrincipal
from dataclasses import dataclass
from email_validator import EmailNotValidError, validate_email
from sqlalchemy.exc import IntegrityError
from app.security.tokens import (
    generate_customer_email_change_token,
    hash_customer_email_change_token,
)
from app.security.passwords import PasswordManager
from app.services.auth_audit import add_auth_audit_event, persist_auth_audit_event
from app.services.email_outbox import EmailOutboxService


class CustomerProfileService:
    """Read and update only the active profile of the authenticated customer."""

    def __init__(
        self,
        users: UserRepository,
        uow: SqlAlchemyUnitOfWork | None = None,
    ) -> None:
        self.users = users
        self.uow = uow

    def get_own_profile(self, *, principal: AuthenticatedPrincipal) -> User:
        """Return the active profile for the authenticated customer only.

        The permission is enforced again at the service boundary so this use case
        remains protected when called outside its HTTP endpoint. The repository
        query additionally constrains the row to role=customer and is_active=true.
        """
        ensure_role_has_permissions(
            principal.user.role, Permission.CUSTOMER_PROFILE_READ_OWN
        )
        customer = self.users.get_active_customer_by_id(principal.user.id)
        if customer is None:
            raise ResourceNotFoundError("Customer profile")
        return customer

    def update_own_profile(
        self,
        *,
        principal: AuthenticatedPrincipal,
        updates: Mapping[str, object],
    ) -> User:
        """Apply an allowlisted partial update to the authenticated customer.

        The caller cannot select a target user. The row is locked for the duration
        of the write transaction. Only ``full_name`` and ``phone`` are editable;
        changing a phone invalidates its previous verification timestamp.
        """
        ensure_role_has_permissions(
            principal.user.role, Permission.CUSTOMER_PROFILE_UPDATE_OWN
        )
        if self.uow is None:
            raise RuntimeError("A Unit of Work is required for profile updates.")
        if not updates or not set(updates).issubset({"full_name", "phone"}):
            raise ValueError("Profile updates must contain editable fields only.")

        with rollback_on_error(self.uow):
            customer = self.users.get_active_customer_by_id_for_update(principal.user.id)
            if customer is None:
                raise ResourceNotFoundError("Customer profile")

            changed_fields: list[str] = []
            phone_verification_reset = False

            if "full_name" in updates:
                supplied_name = updates["full_name"]
                if not isinstance(supplied_name, str):
                    raise ValueError("Full name must be a non-null string.")
                normalized_name = " ".join(supplied_name.split())
                if not normalized_name or len(normalized_name) > 150:
                    raise ValueError("Full name must contain 1 to 150 characters.")
                if normalized_name != customer.full_name:
                    customer.full_name = normalized_name
                    changed_fields.append("full_name")

            if "phone" in updates:
                supplied_phone = updates["phone"]
                normalized_phone = self._normalize_phone(supplied_phone)
                if normalized_phone != customer.phone:
                    customer.phone = normalized_phone
                    changed_fields.append("phone")
                    if customer.phone_verified_at is not None:
                        customer.phone_verified_at = None
                        phone_verification_reset = True

            # A no-op PATCH should not create audit noise or change updated_at.
            if not changed_fields:
                self.uow.rollback()
                return customer

            now = datetime.now(UTC)
            customer.updated_at = now
            self.uow.audit_logs.add(
                AuditLog(
                    actor_user_id=customer.id,
                    action="customer.profile.updated",
                    entity_type="customer_profile",
                    entity_id=str(customer.id),
                    before_data=None,
                    after_data={
                        "changed_fields": changed_fields,
                        "phone_verification_reset": phone_verification_reset,
                    },
                )
            )
            self.uow.commit()
            return customer

    @staticmethod
    def _normalize_phone(value: object) -> str | None:
        """Normalize a validated phone value defensively at the service boundary."""
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Phone must be a string or null.")
        candidate = value.strip()
        if not candidate:
            raise ValueError("Use null to clear the phone number.")
        if len(value) > 30:
            raise ValueError("Phone cannot exceed 30 characters.")
        if not re.fullmatch(r"\+?[0-9][0-9\s().-]*", candidate):
            raise ValueError("Phone contains unsupported characters or formatting.")
        digits = "".join(character for character in candidate if character.isdigit())
        if not 7 <= len(digits) <= 15:
            raise ValueError("Phone must contain between 7 and 15 digits.")
        return ("+" if candidate.startswith("+") else "") + digits


@dataclass(frozen=True, slots=True)
class CustomerEmailChangeResult:
    """Non-sensitive result of a verified email-change operation."""

    user: User
    revoked_session_count: int


class CustomerEmailChangeService:
    """Change a customer's email only after a one-time link proves address control."""

    def __init__(
        self,
        *,
        uow: SqlAlchemyUnitOfWork,
        passwords: PasswordManager,
        email_outbox: EmailOutboxService,
        token_ttl: timedelta,
    ) -> None:
        self.uow = uow
        self.passwords = passwords
        self.email_outbox = email_outbox
        self.token_ttl = token_ttl

    def request_email_change(
        self,
        *,
        principal: AuthenticatedPrincipal,
        new_email: str,
        current_password: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
        request_id: str | None = None,
        now: datetime | None = None,
    ) -> bool:
        """Queue a verification message without changing the account email.

        The HTTP response is generic whether the address is eligible or already
        associated with an account. A current-password check is required because
        changing an account's login identifier is security-sensitive.
        """
        ensure_role_has_permissions(principal.user.role, Permission.CUSTOMER_EMAIL_CHANGE_OWN)
        self._ensure_delivery_available()
        current_time = self._aware_now(now)
        normalized_email = self._normalize_email(new_email)

        try:
            customer = self.uow.users.get_active_customer_by_id_for_update(principal.user.id)
            if customer is None:
                raise ResourceNotFoundError("Customer profile")

            password_check = self.passwords.verify_and_update(
                current_password, customer.password_hash
            )
            if not password_check.verified:
                self.uow.rollback()
                persist_auth_audit_event(
                    self.uow,
                    action="auth.customer.email_change.request_failed",
                    actor_user_id=principal.user.id,
                    session_id=principal.session.id,
                    ip_address=ip_address,
                    user_agent=user_agent,
                    metadata={"outcome": "failure", "reason": "invalid_credentials", "request_id": request_id},
                )
                raise AuthenticationFailedError()

            if normalized_email == (customer.email or "").strip().lower():
                self.uow.rollback()
                return False

            self.uow.users.lock_email_address(normalized_email)
            existing_user = self.uow.users.get_by_email(normalized_email)
            if existing_user is not None and existing_user.id != customer.id:
                self._record_ineligible_request(
                    principal=principal,
                    ip_address=ip_address,
                    user_agent=user_agent,
                    request_id=request_id,
                    reason="email_unavailable",
                )
                return False

            # Release expired reservations for this target before checking the
            # pending-email unique index. Expired requests are never reusable.
            self.uow.customer_email_change_requests.revoke_expired_for_email(
                email=normalized_email, revoked_at=current_time
            )
            pending_for_target = self.uow.customer_email_change_requests.get_pending_by_email_for_update(
                email=normalized_email
            )
            if pending_for_target is not None and pending_for_target.user_id != customer.id:
                self._record_ineligible_request(
                    principal=principal,
                    ip_address=ip_address,
                    user_agent=user_agent,
                    request_id=request_id,
                    reason="email_unavailable",
                )
                return False

            self.uow.customer_email_change_requests.revoke_pending_for_user(
                user_id=customer.id, revoked_at=current_time
            )

            token = generate_customer_email_change_token()
            expires_at = current_time + self.token_ttl
            request_row = CustomerEmailChangeRequest(
                user_id=customer.id,
                requested_email=normalized_email,
                token_hash=hash_customer_email_change_token(token),
                expires_at=expires_at,
                created_at=current_time,
            )
            self.uow.customer_email_change_requests.add(request_row)

            if password_check.replacement_hash:
                customer.password_hash = password_check.replacement_hash

            queued = self.email_outbox.enqueue(
                self.uow,
                template="customer_email_change",
                recipient=normalized_email,
                token=token,
                expires_at=expires_at,
            )
            if queued is None:
                raise CustomerEmailChangeDeliveryUnavailableError()

            add_auth_audit_event(
                self.uow,
                action="auth.customer.email_change.requested",
                actor_user_id=customer.id,
                session_id=principal.session.id,
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={"outcome": "verification_queued", "request_id": request_id},
            )
            self.uow.commit()
            return True
        except IntegrityError as exc:
            self.uow.rollback()
            constraint_name = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if constraint_name in {
                "uq_customer_email_change_pending_email",
                "uq_customer_email_change_pending_user",
            }:
                self._persist_ineligible_audit(
                    principal=principal,
                    ip_address=ip_address,
                    user_agent=user_agent,
                    request_id=request_id,
                    reason="email_unavailable",
                )
                return False
            raise
        except ResourceNotFoundError:
            self.uow.rollback()
            raise
        except AuthenticationFailedError:
            raise
        except Exception:
            self.uow.rollback()
            raise

    def verify_email_change(
        self,
        *,
        principal: AuthenticatedPrincipal,
        raw_token: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
        request_id: str | None = None,
        now: datetime | None = None,
    ) -> CustomerEmailChangeResult:
        """Consume a token and atomically replace the customer's verified email."""
        ensure_role_has_permissions(principal.user.role, Permission.CUSTOMER_EMAIL_CHANGE_OWN)
        current_time = self._aware_now(now)
        try:
            try:
                token_hash = hash_customer_email_change_token(raw_token)
            except ValueError:
                raise InvalidCustomerEmailChangeTokenError() from None

            # Resolve owner without a row lock first, then lock user -> request.
            # This preserves the same lock order as request_email_change and
            # avoids user/request row-lock inversion between concurrent calls.
            token_record = self.uow.customer_email_change_requests.get_by_hash(token_hash)
            if token_record is None or token_record.user_id != principal.user.id:
                raise InvalidCustomerEmailChangeTokenError()

            customer = self.uow.users.get_active_customer_by_id_for_update(principal.user.id)
            if customer is None:
                raise InvalidCustomerEmailChangeTokenError()

            self.uow.users.lock_email_address(token_record.requested_email)
            request_row = self.uow.customer_email_change_requests.get_by_hash_for_update(token_hash)
            if (
                request_row is None
                or request_row.user_id != customer.id
                or request_row.consumed_at is not None
                or request_row.revoked_at is not None
                or request_row.expires_at <= current_time
            ):
                raise InvalidCustomerEmailChangeTokenError()

            existing_user = self.uow.users.get_by_email_for_update(request_row.requested_email)
            if existing_user is not None and existing_user.id != customer.id:
                raise InvalidCustomerEmailChangeTokenError()

            old_email = customer.email
            if old_email and old_email.strip().lower() == request_row.requested_email.lower():
                raise InvalidCustomerEmailChangeTokenError()

            customer.email = request_row.requested_email
            customer.email_verified_at = current_time
            customer.updated_at = current_time
            request_row.consumed_at = current_time

            self.uow.customer_email_change_requests.revoke_pending_for_user(
                user_id=customer.id,
                revoked_at=current_time,
                exclude_request_id=request_row.id,
            )
            self.uow.email_verification_tokens.invalidate_active_for_user(
                user_id=customer.id, used_at=current_time
            )
            revoked_sessions = self.uow.user_sessions.revoke_other_active_for_user(
                user_id=customer.id,
                current_session_id=principal.session.id,
                revoked_at=current_time,
            )

            # Notify the previous address in the same transaction. The recipient
            # and message body are encrypted by the existing outbox service.
            if old_email:
                try:
                    previous_address = self._normalize_email(old_email)
                except ValueError:
                    # A malformed legacy address must not block a verified
                    # account-email update; no notification can be safely sent.
                    previous_address = None
                if previous_address:
                    self.email_outbox.enqueue(
                        self.uow,
                        template="customer_email_changed",
                        recipient=previous_address,
                        token=None,
                    )

            add_auth_audit_event(
                self.uow,
                action="auth.customer.email_change.completed",
                actor_user_id=customer.id,
                session_id=principal.session.id,
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={
                    "outcome": "success",
                    "revoked_session_count": revoked_sessions,
                    "request_id": request_id,
                },
            )
            self.uow.commit()
            return CustomerEmailChangeResult(
                user=customer,
                revoked_session_count=revoked_sessions,
            )
        except InvalidCustomerEmailChangeTokenError:
            self.uow.rollback()
            persist_auth_audit_event(
                self.uow,
                action="auth.customer.email_change.verification_failed",
                actor_user_id=principal.user.id,
                session_id=principal.session.id,
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={"outcome": "failure", "reason": "invalid_or_expired_token", "request_id": request_id},
            )
            raise
        except IntegrityError as exc:
            self.uow.rollback()
            constraint_name = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if constraint_name in {"uq_users_email_lower", "uq_customer_email_change_pending_email"}:
                raise InvalidCustomerEmailChangeTokenError() from None
            raise
        except Exception:
            self.uow.rollback()
            raise

    def _record_ineligible_request(
        self,
        *,
        principal: AuthenticatedPrincipal,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
        reason: str,
    ) -> None:
        self.uow.rollback()
        self._persist_ineligible_audit(
            principal=principal,
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
            reason=reason,
        )

    def _persist_ineligible_audit(
        self,
        *,
        principal: AuthenticatedPrincipal,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
        reason: str,
    ) -> None:
        # No email address or token is included in audit metadata.
        persist_auth_audit_event(
            self.uow,
            action="auth.customer.email_change.request_ignored",
            actor_user_id=principal.user.id,
            session_id=principal.session.id,
            ip_address=ip_address,
            user_agent=user_agent,
            metadata={"outcome": "ignored", "reason": reason, "request_id": request_id},
        )

    def _ensure_delivery_available(self) -> None:
        settings = self.email_outbox.settings
        if not settings.email_outbox_enabled or settings.email_delivery_mode == "disabled":
            raise CustomerEmailChangeDeliveryUnavailableError()

    @staticmethod
    def _aware_now(value: datetime | None) -> datetime:
        current = value or datetime.now(UTC)
        if current.tzinfo is None or current.utcoffset() is None:
            raise ValueError("now must be timezone-aware.")
        return current.astimezone(UTC)

    @staticmethod
    def _normalize_email(value: str) -> str:
        if not isinstance(value, str):
            raise ValueError("Email address must be a string.")
        try:
            validated = validate_email(value.strip(), check_deliverability=False)
        except EmailNotValidError as exc:
            raise ValueError("Email address is invalid.") from exc
        normalized = validated.normalized.lower()
        if len(normalized) > 254:
            raise ValueError("Email address cannot exceed 254 characters.")
        return normalized
