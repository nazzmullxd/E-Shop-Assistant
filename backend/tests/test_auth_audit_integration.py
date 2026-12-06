from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.security.tokens import IssuedAccessToken, IssuedRefreshToken
from app.services.authentication import CredentialResult, LoginService
from app.services.errors import AuthenticationFailedError


class FakeRepository:
    def __init__(self) -> None:
        self.items = []

    def add(self, item):  # noqa: ANN001
        self.items.append(item)
        return item


class FakeUow:
    def __init__(self, *, fail_flush: bool = False) -> None:
        self.user_sessions = FakeRepository()
        self.session_refresh_tokens = FakeRepository()
        self.audit_logs = FakeRepository()
        self.fail_flush = fail_flush
        self.commits = 0
        self.rollbacks = 0

    def flush(self) -> None:
        if self.fail_flush:
            raise RuntimeError("flush failed")
        self.user_sessions.items[-1].id = 500

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1


class FakeAuthentication:
    def __init__(self, user=None, error=None):  # noqa: ANN001
        self.user = user
        self.error = error

    def authenticate(self, **kwargs):  # noqa: ANN003
        if self.error:
            raise self.error
        return CredentialResult(user=self.user)


class FakeTokens:
    def generate_refresh_token(self):
        return IssuedRefreshToken(
            token="rt_" + "r" * 64,
            token_hash="a" * 64,
            expires_at=datetime.now(UTC) + timedelta(days=30),
        )

    def issue_access_token(self, **kwargs):  # noqa: ANN003
        return IssuedAccessToken(
            token="access-token",
            token_type="bearer",
            expires_in=900,
            expires_at=datetime.now(UTC) + timedelta(minutes=15),
        )


def _user():
    return SimpleNamespace(
        id=42,
        full_name="Audit Test Customer",
        email="private@example.com",
        role="customer",
        email_verified_at=datetime.now(UTC),
    )


def test_successful_login_audit_is_atomic_with_session_creation() -> None:
    uow = FakeUow()
    service = LoginService(
        uow=uow,  # type: ignore[arg-type]
        authentication=FakeAuthentication(_user()),  # type: ignore[arg-type]
        tokens=FakeTokens(),  # type: ignore[arg-type]
    )
    service.customer_login(
        email="private@example.com",
        password="not-stored-password",
        user_agent="Mozilla/5.0 Chrome/130.0 (Windows NT 10.0)",
        ip_address="198.51.100.44",
        request_id="req-login-success",
    )

    assert uow.commits == 1
    assert uow.rollbacks == 0
    assert len(uow.audit_logs.items) == 1
    event = uow.audit_logs.items[0]
    assert event.action == "auth.login.succeeded"
    assert event.actor_user_id == 42
    assert event.entity_id == "500"
    assert event.after_data["role"] == "customer"
    assert event.after_data["client"]["browser"] == "Chrome"
    assert "private@example.com" not in str(event.after_data)
    assert "not-stored-password" not in str(event.after_data)


def test_failed_login_is_audited_after_credential_transaction_rollback() -> None:
    uow = FakeUow()
    service = LoginService(
        uow=uow,  # type: ignore[arg-type]
        authentication=FakeAuthentication(error=AuthenticationFailedError()),  # type: ignore[arg-type]
        tokens=FakeTokens(),  # type: ignore[arg-type]
    )

    with pytest.raises(AuthenticationFailedError):
        service.customer_login(
            email="unknown@example.com",
            password="wrong-password",
            ip_address="203.0.113.77",
            request_id="req-login-failed",
        )

    assert uow.rollbacks == 1
    assert uow.commits == 1  # The failure event is committed in a fresh transaction.
    event = uow.audit_logs.items[0]
    assert event.action == "auth.login.failed"
    assert event.actor_user_id is None
    assert event.after_data["reason"] == "credentials_rejected"
    assert "unknown@example.com" not in str(event.after_data)
    assert "wrong-password" not in str(event.after_data)
