from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.errors import InvalidEmailVerificationTokenError
from app.models.identity import EmailVerificationToken
from app.security.tokens import hash_email_verification_token
from app.services.registration import CustomerRegistrationService


class FakeUserRepository:
    def __init__(self, existing=None):
        self.by_email = {existing.email: existing} if existing else {}
        self.by_id = {existing.id: existing} if existing else {}
        self.added = []
        self.next_id = 100

    def get_by_email(self, email):
        return self.by_email.get(email)

    def lock_email_address(self, email):
        return None

    def add(self, user):
        user.id = self.next_id
        self.next_id += 1
        self.added.append(user)
        self.by_email[user.email] = user
        self.by_id[user.id] = user
        return user

    def get(self, user_id):
        return self.by_id.get(user_id)


class FakeCustomerEmailChangeRepository:
    def __init__(self):
        self.pending = []

    def get_pending_by_email_for_update(self, *, email):
        return next(
            (
                item
                for item in self.pending
                if item.requested_email.lower() == email.lower()
                and item.consumed_at is None
                and item.revoked_at is None
            ),
            None,
        )

    def revoke_expired_for_email(self, *, email, revoked_at):
        count = 0
        for item in self.pending:
            if (
                item.requested_email.lower() == email.lower()
                and item.consumed_at is None
                and item.revoked_at is None
                and item.expires_at <= revoked_at
            ):
                item.revoked_at = revoked_at
                count += 1
        return count


class FakeEmailVerificationRepository:
    def __init__(self):
        self.tokens = []
        self.next_id = 1

    def add(self, token):
        token.id = self.next_id
        self.next_id += 1
        self.tokens.append(token)
        return token

    def invalidate_active_for_user(self, *, user_id, used_at, exclude_token_id=None):
        count = 0
        for token in self.tokens:
            if token.user_id == user_id and token.used_at is None and token.id != exclude_token_id:
                token.used_at = used_at
                count += 1
        return count

    def get_by_hash_for_update(self, token_hash):
        return next(
            (token for token in self.tokens if token.token_hash.strip() == token_hash), None
        )


class FakeUow:
    def __init__(self, existing=None):
        self.users = FakeUserRepository(existing)
        self.email_verification_tokens = FakeEmailVerificationRepository()
        self.customer_email_change_requests = FakeCustomerEmailChangeRepository()
        self.commits = 0
        self.rollbacks = 0
        self.events = []

    def flush(self):
        return None

    def commit(self):
        self.events.append("commit")
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class FakePasswords:
    def hash_password(self, password):
        return f"argon2id-test-hash::{password}"

    def verify_and_update(self, password, encoded_hash):
        expected = f"argon2id-test-hash::{password}"
        return SimpleNamespace(verified=encoded_hash == expected, replacement_hash=None)


def make_service(existing=None):
    uow = FakeUow(existing)
    service = CustomerRegistrationService(
        uow=uow,
        passwords=FakePasswords(),
        verification_ttl=timedelta(hours=24),
        email_outbox=Mock(),
    )
    return service, uow


def test_registration_creates_customer_only_and_persists_only_token_hash():
    service, uow = make_service()
    result = service.register(
        full_name="  Grocery   Customer ",
        email="  Shopper@Example.COM ",
        password="correct-horse-battery-42",
        phone="  +8801700000000  ",
    )

    user = uow.users.added[0]
    token = uow.email_verification_tokens.tokens[0]
    assert result.account_created is True
    assert result.email == "shopper@example.com"
    assert result.verification_token
    assert user.full_name == "Grocery Customer"
    assert user.email == "shopper@example.com"
    assert user.phone == "+8801700000000"
    assert user.username is None
    assert user.role == "customer"
    assert user.is_active is True
    assert user.email_verified_at is None
    assert user.password_hash.startswith("argon2id-test-hash::")
    assert token.user_id == user.id
    assert token.token_hash == hash_email_verification_token(result.verification_token)
    assert token.token_hash != result.verification_token
    assert uow.commits == 1
    assert uow.rollbacks == 0


def test_public_registration_cannot_assign_a_staff_role():
    service, uow = make_service()
    result = service.register(
        full_name="Customer",
        email="customer@example.com",
        password="correct-horse-battery-42",
    )
    assert uow.users.added[0].role == "customer"
    assert result.account_created


def test_duplicate_verified_email_returns_same_generic_internal_result_without_new_account():
    existing = SimpleNamespace(
        id=10,
        email="customer@example.com",
        role="customer",
        is_active=True,
        email_verified_at=datetime.now(UTC),
    )
    service, uow = make_service(existing)
    result = service.register(
        full_name="Another Name",
        email="CUSTOMER@example.com",
        password="correct-horse-battery-42",
    )
    assert not result.account_created
    assert result.verification_token is None
    assert not uow.users.added
    assert not uow.email_verification_tokens.tokens
    assert uow.commits == 0


def test_duplicate_unverified_customer_gets_a_rotated_verification_token():
    existing = SimpleNamespace(
        id=10,
        email="customer@example.com",
        role="customer",
        is_active=True,
        email_verified_at=None,
        password_hash="argon2id-test-hash::correct-horse-battery-42",
    )
    service, uow = make_service(existing)
    old = EmailVerificationToken(
        user_id=10,
        token_hash="a" * 64,
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    old.id = 1
    uow.email_verification_tokens.tokens.append(old)

    result = service.register(
        full_name="Customer",
        email="customer@example.com",
        password="correct-horse-battery-42",
    )
    assert result.verification_token
    assert old.used_at is not None
    assert len(uow.email_verification_tokens.tokens) == 2
    assert uow.commits == 1


def test_resend_is_generic_for_unknown_or_ineligible_addresses():
    service, uow = make_service()
    result = service.resend_verification(email="unknown@example.com")
    assert result.email == "unknown@example.com"
    assert result.verification_token is None
    assert uow.commits == 0


def test_valid_verification_consumes_token_and_marks_customer_verified():
    service, uow = make_service()
    registered = service.register(
        full_name="Customer",
        email="customer@example.com",
        password="correct-horse-battery-42",
    )
    user = uow.users.added[0]
    service.verify_email(raw_token=registered.verification_token)
    token = uow.email_verification_tokens.tokens[0]
    assert user.email_verified_at is not None
    assert token.used_at is not None
    assert uow.commits == 2


def test_verification_token_cannot_be_reused():
    service, uow = make_service()
    registered = service.register(
        full_name="Customer",
        email="customer@example.com",
        password="correct-horse-battery-42",
    )
    service.verify_email(raw_token=registered.verification_token)
    with pytest.raises(InvalidEmailVerificationTokenError):
        service.verify_email(raw_token=registered.verification_token)
    assert uow.rollbacks == 1


def test_expired_verification_token_is_rejected():
    service, uow = make_service()
    registered = service.register(
        full_name="Customer",
        email="customer@example.com",
        password="correct-horse-battery-42",
    )
    uow.email_verification_tokens.tokens[0].expires_at = datetime.now(UTC) - timedelta(seconds=1)
    with pytest.raises(InvalidEmailVerificationTokenError):
        service.verify_email(raw_token=registered.verification_token)


def test_malformed_verification_token_is_rejected():
    service, _ = make_service()
    with pytest.raises(InvalidEmailVerificationTokenError):
        service.verify_email(raw_token="too-short")


def test_duplicate_unverified_email_does_not_issue_link_for_wrong_password():
    existing = SimpleNamespace(
        id=10,
        email="customer@example.com",
        role="customer",
        is_active=True,
        email_verified_at=None,
        password_hash="argon2id-test-hash::original-password-123",
    )
    service, uow = make_service(existing)
    result = service.register(
        full_name="Attacker",
        email="customer@example.com",
        password="different-password-123",
    )
    assert result.verification_token is None
    assert not uow.email_verification_tokens.tokens
    assert uow.commits == 0


class RecordingEmailOutbox:
    def enqueue(self, uow, **kwargs):
        uow.events.append(("outbox", kwargs))


def test_registration_stages_encrypted_email_before_same_transaction_commit():
    uow = FakeUow()
    service = CustomerRegistrationService(
        uow=uow,
        passwords=FakePasswords(),
        email_outbox=RecordingEmailOutbox(),
    )
    result = service.register(
        full_name="Customer",
        email="customer@example.com",
        password="correct-horse-battery-42",
    )
    assert result.verification_token
    assert uow.events[0][0] == "outbox"
    assert uow.events[0][1]["template"] == "email_verification"
    assert uow.events[0][1]["recipient"] == "customer@example.com"
    assert uow.events[0][1]["token"] == result.verification_token
    assert uow.events[-1] == "commit"


def test_registration_does_not_claim_an_email_reserved_by_a_pending_email_change():
    service, uow = make_service()
    pending = SimpleNamespace(
        requested_email="reserved@example.com",
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
        consumed_at=None,
        revoked_at=None,
    )
    uow.customer_email_change_requests.pending.append(pending)

    result = service.register(
        full_name="New Customer",
        email="RESERVED@example.com",
        password="correct-horse-battery-42",
    )

    assert result.account_created is False
    assert result.verification_token is None
    assert not uow.users.added
    assert uow.commits == 0
    assert uow.rollbacks == 1


def test_verification_issuance_paths_stage_audit_and_outbox_before_commit(monkeypatch):
    from unittest.mock import Mock

    service, uow = make_service()
    outbox = Mock()
    service.email_outbox = outbox
    audit = Mock()
    monkeypatch.setattr("app.services.registration.add_auth_audit_event", audit)
    outbox.enqueue.side_effect = lambda *args, **kwargs: uow.events.append("enqueue")
    args = dict(full_name="Customer", email="customer@example.com", password="valid-password-42")
    results = [
        service.register(**args),
        service.register(**args),
        service.resend_verification(email=args["email"]),
    ]
    assert [call.kwargs["action"] for call in audit.call_args_list] == [
        "auth.customer.registered",
        "auth.email_verification.issued",
        "auth.email_verification.resent",
        "auth.email_verification.resent",
    ]
    assert [call.kwargs["token"] for call in outbox.enqueue.call_args_list] == [
        result.verification_token for result in results
    ]
    assert uow.events == ["enqueue", "commit"] * 3
    assert uow.rollbacks == 0
