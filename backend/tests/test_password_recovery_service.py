from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest

from app.errors import InvalidPasswordResetTokenError
from app.models.identity import PasswordResetToken, User
from app.security.tokens import hash_password_reset_token
from app.services.registration import PasswordRecoveryService


class FakePasswordResetRepository:
    def __init__(self):
        self.tokens: dict[str, PasswordResetToken] = {}
        self.added: list[PasswordResetToken] = []
        self.invalidated: list[tuple[int, datetime]] = []
        self.calls: list[str] = []

    def add(self, token):
        self.added.append(token)
        self.tokens[token.token_hash] = token
        return token

    def invalidate_active_for_user(self, *, user_id, used_at):
        self.calls.append("invalidate")
        self.invalidated.append((user_id, used_at))
        for token in self.tokens.values():
            if token.user_id == user_id and token.used_at is None:
                token.used_at = used_at
        return 1

    def get_by_hash(self, token_hash):
        self.calls.append("hint")
        return self.tokens.get(token_hash)

    def get_by_hash_for_update(self, token_hash):
        self.calls.append("lock_token")
        return self.tokens.get(token_hash)


class FakeUserRepository:
    def __init__(self, user=None):
        self.user = user
        self.calls: list[str] = []

    def get_by_email_for_update(self, email):
        self.calls.append("lock_email")
        if self.user and (self.user.email or "").lower() == email:
            return self.user
        return None

    def get_by_id_for_update(self, user_id):
        self.calls.append("lock_user")
        return self.user if self.user and self.user.id == user_id else None


class FakeUnitOfWork:
    def __init__(self, user=None):
        self.users = FakeUserRepository(user)
        self.password_reset_tokens = FakePasswordResetRepository()
        self.user_sessions = Mock()
        self.user_sessions.revoke_all_active_for_user.return_value = 2
        self.commits = 0
        self.rollbacks = 0
        self.events = []

    def commit(self):
        self.events.append("commit")
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class FakePasswords:
    def hash_password(self, password):
        assert password == "correct-horse-battery-42"
        return "argon2id$replacement"


@pytest.fixture
def active_user():
    return User(
        id=41,
        full_name="Test Customer",
        email="customer@example.com",
        password_hash="argon2id$old",
        role="customer",
        is_active=True,
    )


def test_request_reset_issues_only_hashed_token_for_active_user(active_user):
    uow = FakeUnitOfWork(active_user)
    service = PasswordRecoveryService(uow=uow, passwords=FakePasswords(), email_outbox=Mock())

    result = service.request_reset(email=" CUSTOMER@example.com ")

    assert result.email == "customer@example.com"
    assert result.reset_token and result.reset_token.startswith("pr_")
    assert len(uow.password_reset_tokens.added) == 1
    stored = uow.password_reset_tokens.added[0]
    assert stored.token_hash == hash_password_reset_token(result.reset_token)
    assert result.reset_token not in stored.token_hash
    assert stored.user_id == active_user.id
    assert stored.expires_at > datetime.now(UTC)
    assert uow.commits == 1
    assert uow.rollbacks == 0


def test_request_reset_returns_generic_internal_result_for_unknown_user():
    uow = FakeUnitOfWork(None)
    service = PasswordRecoveryService(uow=uow, passwords=FakePasswords(), email_outbox=Mock())

    result = service.request_reset(email="unknown@example.com")

    assert result.email == "unknown@example.com"
    assert result.reset_token is None
    assert not uow.password_reset_tokens.added
    assert uow.commits == 1
    assert uow.rollbacks == 0


def test_request_reset_does_not_issue_for_inactive_user(active_user):
    active_user.is_active = False
    uow = FakeUnitOfWork(active_user)
    result = PasswordRecoveryService(
        uow=uow, passwords=FakePasswords(), email_outbox=Mock()
    ).request_reset(email="customer@example.com")
    assert result.reset_token is None
    assert not uow.password_reset_tokens.added
    assert uow.commits == 1


def test_request_reset_invalidates_previous_unused_tokens(active_user):
    uow = FakeUnitOfWork(active_user)
    old = PasswordResetToken(
        id=5,
        user_id=active_user.id,
        token_hash=hash_password_reset_token("pr_" + "o" * 64),
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
        used_at=None,
    )
    uow.password_reset_tokens.tokens[old.token_hash] = old

    result = PasswordRecoveryService(
        uow=uow, passwords=FakePasswords(), email_outbox=Mock()
    ).request_reset(email="customer@example.com")

    assert result.reset_token is not None
    assert old.used_at is not None
    assert len(uow.password_reset_tokens.added) == 1
    assert uow.commits == 1


def test_successful_reset_consumes_tokens_changes_password_and_revokes_sessions(active_user):
    uow = FakeUnitOfWork(active_user)
    raw = "pr_" + "a" * 64
    token = PasswordResetToken(
        id=9,
        user_id=active_user.id,
        token_hash=hash_password_reset_token(raw),
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
        used_at=None,
    )
    uow.password_reset_tokens.tokens[token.token_hash] = token
    sibling = PasswordResetToken(
        id=90,
        user_id=active_user.id,
        token_hash=hash_password_reset_token("pr_" + "s" * 64),
        expires_at=datetime.now(UTC) + timedelta(minutes=15),
        used_at=None,
    )
    uow.password_reset_tokens.tokens[sibling.token_hash] = sibling
    service = PasswordRecoveryService(uow=uow, passwords=FakePasswords(), email_outbox=Mock())

    result = service.reset_password(raw_token=raw, new_password="correct-horse-battery-42")

    assert result.email == "customer@example.com"
    assert result.revoked_sessions == 2
    assert active_user.password_hash == "argon2id$replacement"
    assert active_user.updated_at is not None
    assert token.used_at is not None
    assert sibling.used_at is not None
    uow.user_sessions.revoke_all_active_for_user.assert_called_once()
    assert uow.commits == 1
    assert uow.rollbacks == 0
    assert uow.users.calls == ["lock_user"]
    assert uow.password_reset_tokens.calls == ["hint", "lock_token", "invalidate"]


def test_reset_uses_user_then_token_lock_order(active_user):
    uow = FakeUnitOfWork(active_user)
    raw = "pr_" + "b" * 64
    token = PasswordResetToken(
        id=10,
        user_id=active_user.id,
        token_hash=hash_password_reset_token(raw),
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
        used_at=None,
    )
    uow.password_reset_tokens.tokens[token.token_hash] = token
    PasswordRecoveryService(uow=uow, passwords=FakePasswords(), email_outbox=Mock()).reset_password(
        raw_token=raw, new_password="correct-horse-battery-42"
    )
    assert uow.users.calls == ["lock_user"]
    assert uow.password_reset_tokens.calls == ["hint", "lock_token", "invalidate"]


def test_expired_reset_token_is_rejected_and_transaction_rolled_back(active_user):
    uow = FakeUnitOfWork(active_user)
    raw = "pr_" + "c" * 64
    token = PasswordResetToken(
        id=11,
        user_id=active_user.id,
        token_hash=hash_password_reset_token(raw),
        expires_at=datetime.now(UTC) - timedelta(seconds=1),
        used_at=None,
    )
    uow.password_reset_tokens.tokens[token.token_hash] = token

    with pytest.raises(InvalidPasswordResetTokenError):
        PasswordRecoveryService(
            uow=uow, passwords=FakePasswords(), email_outbox=Mock()
        ).reset_password(raw_token=raw, new_password="correct-horse-battery-42")

    assert uow.commits == 0
    assert uow.rollbacks == 1
    uow.user_sessions.revoke_all_active_for_user.assert_not_called()


def test_reused_reset_token_is_rejected(active_user):
    uow = FakeUnitOfWork(active_user)
    raw = "pr_" + "d" * 64
    token = PasswordResetToken(
        id=12,
        user_id=active_user.id,
        token_hash=hash_password_reset_token(raw),
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
        used_at=datetime.now(UTC),
    )
    uow.password_reset_tokens.tokens[token.token_hash] = token

    with pytest.raises(InvalidPasswordResetTokenError):
        PasswordRecoveryService(
            uow=uow, passwords=FakePasswords(), email_outbox=Mock()
        ).reset_password(raw_token=raw, new_password="correct-horse-battery-42")

    assert uow.rollbacks == 1
    uow.user_sessions.revoke_all_active_for_user.assert_not_called()


def test_inactive_user_cannot_reset_password(active_user):
    active_user.is_active = False
    uow = FakeUnitOfWork(active_user)
    raw = "pr_" + "e" * 64
    token = PasswordResetToken(
        id=13,
        user_id=active_user.id,
        token_hash=hash_password_reset_token(raw),
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
        used_at=None,
    )
    uow.password_reset_tokens.tokens[token.token_hash] = token

    with pytest.raises(InvalidPasswordResetTokenError):
        PasswordRecoveryService(
            uow=uow, passwords=FakePasswords(), email_outbox=Mock()
        ).reset_password(raw_token=raw, new_password="correct-horse-battery-42")
    assert uow.rollbacks == 1


def test_malformed_reset_token_is_rejected():
    uow = FakeUnitOfWork()
    with pytest.raises(InvalidPasswordResetTokenError):
        PasswordRecoveryService(
            uow=uow, passwords=FakePasswords(), email_outbox=Mock()
        ).reset_password(raw_token="short", new_password="correct-horse-battery-42")
    assert uow.rollbacks == 0


class RecordingEmailOutbox:
    def enqueue(self, uow, **kwargs):
        uow.events.append(("outbox", kwargs))


def test_password_reset_email_is_staged_with_reset_token_transaction():
    active_user = User(
        id=88,
        full_name="Test Customer",
        email="customer@example.com",
        password_hash="argon2id$old",
        role="customer",
        is_active=True,
    )
    uow = FakeUnitOfWork(active_user)
    service = PasswordRecoveryService(
        uow=uow,
        passwords=FakePasswords(),
        email_outbox=RecordingEmailOutbox(),
    )
    result = service.request_reset(email="customer@example.com")
    assert result.reset_token
    assert uow.events[0][0] == "outbox"
    assert uow.events[0][1]["template"] == "password_reset"
    assert uow.events[0][1]["token"] == result.reset_token
    assert uow.events[-1] == "commit"
