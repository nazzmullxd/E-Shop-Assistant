from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.errors import (
    AuthenticationFailedError,
    CustomerEmailChangeDeliveryUnavailableError,
    InvalidCustomerEmailChangeTokenError,
)
from app.security.passwords import PasswordCheck
from app.security.tokens import (
    generate_customer_email_change_token,
    hash_customer_email_change_token,
)
from app.services.customer_profile import CustomerEmailChangeService


class FakeUserRepository:
    def __init__(self, customer, other_users=None):
        self.customer = customer
        self.other_users = other_users or []
        self.locked_ids = []

    def get_active_customer_by_id_for_update(self, user_id):
        self.locked_ids.append(user_id)
        if (
            self.customer
            and self.customer.id == user_id
            and self.customer.is_active
            and self.customer.role == "customer"
        ):
            return self.customer
        return None

    def lock_email_address(self, email):
        return None

    def get_by_email(self, email):
        for user in [self.customer, *self.other_users]:
            if user and (user.email or "").strip().casefold() == email.casefold():
                return user
        return None

    def get_by_email_for_update(self, email):
        return self.get_by_email(email)


class FakeEmailChangeRepository:
    def __init__(self, rows=None):
        self.rows = rows or []
        self.added = []

    def add(self, row):
        self.rows.append(row)
        self.added.append(row)
        return row

    def get_by_hash(self, token_hash):
        return next((row for row in self.rows if row.token_hash == token_hash), None)

    def get_by_hash_for_update(self, token_hash):
        return self.get_by_hash(token_hash)

    def get_pending_by_email_for_update(self, *, email):
        return next(
            (
                row
                for row in self.rows
                if row.requested_email.casefold() == email.casefold()
                and row.consumed_at is None
                and row.revoked_at is None
            ),
            None,
        )

    def revoke_expired_for_email(self, *, email, revoked_at):
        count = 0
        for row in self.rows:
            if (
                row.requested_email.casefold() == email.casefold()
                and row.consumed_at is None
                and row.revoked_at is None
                and row.expires_at <= revoked_at
            ):
                row.revoked_at = revoked_at
                count += 1
        return count

    def revoke_pending_for_user(self, *, user_id, revoked_at, exclude_request_id=None):
        count = 0
        for row in self.rows:
            if (
                row.user_id == user_id
                and row.id != exclude_request_id
                and row.consumed_at is None
                and row.revoked_at is None
            ):
                row.revoked_at = revoked_at
                count += 1
        return count


class FakeAuditRepository:
    def __init__(self):
        self.events = []

    def add(self, event):
        self.events.append(event)
        return event


class FakeEmailVerificationRepository:
    def __init__(self):
        self.invalidated = []

    def invalidate_active_for_user(self, **kwargs):
        self.invalidated.append(kwargs)
        return 2


class FakeSessionRepository:
    def __init__(self, count=2):
        self.count = count
        self.calls = []

    def revoke_other_active_for_user(self, **kwargs):
        self.calls.append(kwargs)
        return self.count


class FakeOutboxService:
    def __init__(self, enabled=True):
        self.settings = SimpleNamespace(
            email_outbox_enabled=enabled,
            email_delivery_mode="console" if enabled else "disabled",
        )
        self.messages = []

    def enqueue(self, uow, **kwargs):
        self.messages.append(kwargs)
        return SimpleNamespace(**kwargs)


class FakePasswords:
    def __init__(self, verified=True, replacement_hash=None):
        self.verified = verified
        self.replacement_hash = replacement_hash
        self.calls = []

    def verify_and_update(self, password, encoded_hash):
        self.calls.append((password, encoded_hash))
        return PasswordCheck(verified=self.verified, replacement_hash=self.replacement_hash)


class FakeUnitOfWork:
    def __init__(self, customer, *, rows=None, other_users=None, fail_commit=False):
        self.users = FakeUserRepository(customer, other_users)
        self.customer_email_change_requests = FakeEmailChangeRepository(rows)
        self.email_verification_tokens = FakeEmailVerificationRepository()
        self.user_sessions = FakeSessionRepository()
        self.audit_logs = FakeAuditRepository()
        self.commits = 0
        self.rollbacks = 0
        self.fail_commit = fail_commit

    def commit(self):
        self.commits += 1
        if self.fail_commit:
            raise RuntimeError("database write failed")

    def rollback(self):
        self.rollbacks += 1


NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)


def make_customer():
    return SimpleNamespace(
        id=17,
        role="customer",
        is_active=True,
        email="old@example.com",
        email_verified_at=NOW - timedelta(days=10),
        password_hash="$argon2id$existing-hash",
        updated_at=NOW - timedelta(days=1),
    )


def make_principal(*, user_id=17, role="customer", session_id=81):
    return SimpleNamespace(
        user=SimpleNamespace(id=user_id, role=role),
        session=SimpleNamespace(id=session_id),
    )


def make_service(uow, *, passwords=None, outbox=None, ttl=timedelta(minutes=30)):
    return CustomerEmailChangeService(
        uow=uow,
        passwords=passwords or FakePasswords(),
        email_outbox=outbox or FakeOutboxService(),
        token_ttl=ttl,
    )


def test_request_queues_encrypted_outbox_template_without_changing_current_email():
    customer = make_customer()
    uow = FakeUnitOfWork(customer)
    outbox = FakeOutboxService()
    service = make_service(uow, outbox=outbox)

    queued = service.request_email_change(
        principal=make_principal(),
        new_email="  New.Customer@Example.com ",
        current_password="current-password",
        now=NOW,
    )

    assert queued is True
    assert customer.email == "old@example.com"
    assert customer.email_verified_at == NOW - timedelta(days=10)
    assert len(uow.customer_email_change_requests.added) == 1
    request = uow.customer_email_change_requests.added[0]
    assert request.requested_email == "new.customer@example.com"
    assert request.expires_at == NOW + timedelta(minutes=30)
    assert request.token_hash != outbox.messages[0]["token"]
    assert outbox.messages[0]["template"] == "customer_email_change"
    assert outbox.messages[0]["recipient"] == "new.customer@example.com"
    assert uow.commits == 1
    assert uow.audit_logs.events[-1].action == "auth.customer.email_change.requested"


def test_request_rejects_wrong_current_password_and_does_not_queue():
    customer = make_customer()
    uow = FakeUnitOfWork(customer)
    outbox = FakeOutboxService()
    service = make_service(uow, passwords=FakePasswords(verified=False), outbox=outbox)

    with pytest.raises(AuthenticationFailedError):
        service.request_email_change(
            principal=make_principal(),
            new_email="new@example.com",
            current_password="wrong-password",
            now=NOW,
        )

    assert outbox.messages == []
    assert uow.customer_email_change_requests.added == []
    assert uow.rollbacks == 1
    assert uow.commits == 1  # separate, privacy-safe failed-attempt audit
    assert uow.audit_logs.events[-1].action == "auth.customer.email_change.request_failed"


def test_request_returns_generic_ineligible_result_when_email_belongs_to_another_user():
    customer = make_customer()
    other = SimpleNamespace(id=29, email="claimed@example.com")
    uow = FakeUnitOfWork(customer, other_users=[other])
    outbox = FakeOutboxService()
    service = make_service(uow, outbox=outbox)

    queued = service.request_email_change(
        principal=make_principal(),
        new_email="CLAIMED@example.com",
        current_password="current-password",
        now=NOW,
    )

    assert queued is False
    assert outbox.messages == []
    assert uow.customer_email_change_requests.added == []
    assert uow.audit_logs.events[-1].after_data["reason"] == "email_unavailable"


def test_request_revokes_previous_pending_request_before_issuing_new_one():
    customer = make_customer()
    old = SimpleNamespace(
        id=4,
        user_id=17,
        requested_email="older@example.com",
        consumed_at=None,
        revoked_at=None,
        expires_at=NOW + timedelta(minutes=5),
    )
    uow = FakeUnitOfWork(customer, rows=[old])
    service = make_service(uow)

    service.request_email_change(
        principal=make_principal(),
        new_email="new@example.com",
        current_password="current-password",
        now=NOW,
    )

    assert old.revoked_at == NOW
    assert len(uow.customer_email_change_requests.added) == 1


def test_request_requires_durable_email_delivery_configuration():
    uow = FakeUnitOfWork(make_customer())
    service = make_service(uow, outbox=FakeOutboxService(enabled=False))
    with pytest.raises(CustomerEmailChangeDeliveryUnavailableError):
        service.request_email_change(
            principal=make_principal(),
            new_email="new@example.com",
            current_password="current-password",
            now=NOW,
        )
    assert uow.commits == 0


def test_staff_cannot_request_customer_email_change():
    uow = FakeUnitOfWork(make_customer())
    service = make_service(uow)
    with pytest.raises(Exception) as exc_info:
        service.request_email_change(
            principal=make_principal(role="manager"),
            new_email="new@example.com",
            current_password="password",
            now=NOW,
        )
    assert getattr(exc_info.value, "code", None) == "PERMISSION_DENIED"
    assert uow.users.locked_ids == []


def test_verify_changes_email_only_after_token_and_notifies_old_address():
    customer = make_customer()
    token = generate_customer_email_change_token()
    request = SimpleNamespace(
        id=22,
        user_id=17,
        requested_email="new@example.com",
        token_hash=hash_customer_email_change_token(token),
        expires_at=NOW + timedelta(minutes=10),
        consumed_at=None,
        revoked_at=None,
    )
    uow = FakeUnitOfWork(customer, rows=[request])
    outbox = FakeOutboxService()
    service = make_service(uow, outbox=outbox)

    result = service.verify_email_change(principal=make_principal(), raw_token=token, now=NOW)

    assert result.user is customer
    assert result.revoked_session_count == 2
    assert customer.email == "new@example.com"
    assert customer.email_verified_at == NOW
    assert customer.updated_at == NOW
    assert request.consumed_at == NOW
    assert uow.email_verification_tokens.invalidated == [{"user_id": 17, "used_at": NOW}]
    assert uow.user_sessions.calls[0]["current_session_id"] == 81
    assert outbox.messages == [
        {"template": "customer_email_changed", "recipient": "old@example.com", "token": None}
    ]
    assert uow.audit_logs.events[-1].action == "auth.customer.email_change.completed"
    assert uow.commits == 1


def test_verify_rejects_replay_and_does_not_change_email():
    customer = make_customer()
    token = generate_customer_email_change_token()
    request = SimpleNamespace(
        id=22,
        user_id=17,
        requested_email="new@example.com",
        token_hash=hash_customer_email_change_token(token),
        expires_at=NOW + timedelta(minutes=10),
        consumed_at=NOW,
        revoked_at=None,
    )
    uow = FakeUnitOfWork(customer, rows=[request])
    service = make_service(uow)

    with pytest.raises(InvalidCustomerEmailChangeTokenError):
        service.verify_email_change(principal=make_principal(), raw_token=token, now=NOW)

    assert customer.email == "old@example.com"
    assert uow.rollbacks == 1
    assert uow.audit_logs.events[-1].action == "auth.customer.email_change.verification_failed"


def test_verify_rejects_token_owned_by_another_customer():
    customer = make_customer()
    token = generate_customer_email_change_token()
    request = SimpleNamespace(
        id=22,
        user_id=29,
        requested_email="new@example.com",
        token_hash=hash_customer_email_change_token(token),
        expires_at=NOW + timedelta(minutes=10),
        consumed_at=None,
        revoked_at=None,
    )
    uow = FakeUnitOfWork(customer, rows=[request])
    service = make_service(uow)

    with pytest.raises(InvalidCustomerEmailChangeTokenError):
        service.verify_email_change(principal=make_principal(), raw_token=token, now=NOW)
    assert customer.email == "old@example.com"


def test_verify_rejects_expired_token():
    customer = make_customer()
    token = generate_customer_email_change_token()
    request = SimpleNamespace(
        id=22,
        user_id=17,
        requested_email="new@example.com",
        token_hash=hash_customer_email_change_token(token),
        expires_at=NOW - timedelta(seconds=1),
        consumed_at=None,
        revoked_at=None,
    )
    uow = FakeUnitOfWork(customer, rows=[request])
    service = make_service(uow)

    with pytest.raises(InvalidCustomerEmailChangeTokenError):
        service.verify_email_change(principal=make_principal(), raw_token=token, now=NOW)
    assert customer.email == "old@example.com"


def test_verify_rejects_address_claimed_by_another_user_after_request():
    customer = make_customer()
    other = SimpleNamespace(id=29, email="new@example.com")
    token = generate_customer_email_change_token()
    request = SimpleNamespace(
        id=22,
        user_id=17,
        requested_email="new@example.com",
        token_hash=hash_customer_email_change_token(token),
        expires_at=NOW + timedelta(minutes=10),
        consumed_at=None,
        revoked_at=None,
    )
    uow = FakeUnitOfWork(customer, rows=[request], other_users=[other])
    service = make_service(uow)

    with pytest.raises(InvalidCustomerEmailChangeTokenError):
        service.verify_email_change(principal=make_principal(), raw_token=token, now=NOW)
    assert customer.email == "old@example.com"


def test_verify_rolls_back_if_transaction_commit_fails():
    customer = make_customer()
    token = generate_customer_email_change_token()
    request = SimpleNamespace(
        id=22,
        user_id=17,
        requested_email="new@example.com",
        token_hash=hash_customer_email_change_token(token),
        expires_at=NOW + timedelta(minutes=10),
        consumed_at=None,
        revoked_at=None,
    )
    uow = FakeUnitOfWork(customer, rows=[request], fail_commit=True)
    service = make_service(uow)

    with pytest.raises(RuntimeError, match="database write failed"):
        service.verify_email_change(principal=make_principal(), raw_token=token, now=NOW)
    assert uow.rollbacks == 1


def test_verify_does_not_fail_when_legacy_previous_email_is_malformed():
    customer = make_customer()
    customer.email = "not-a-valid-legacy-address"
    token = generate_customer_email_change_token()
    request = SimpleNamespace(
        id=22,
        user_id=17,
        requested_email="new@example.com",
        token_hash=hash_customer_email_change_token(token),
        expires_at=NOW + timedelta(minutes=10),
        consumed_at=None,
        revoked_at=None,
    )
    uow = FakeUnitOfWork(customer, rows=[request])
    outbox = FakeOutboxService()
    service = make_service(uow, outbox=outbox)

    result = service.verify_email_change(principal=make_principal(), raw_token=token, now=NOW)

    assert result.user.email == "new@example.com"
    assert outbox.messages == []
    assert uow.commits == 1
