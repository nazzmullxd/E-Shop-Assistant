from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.security.tokens import IssuedAccessToken, IssuedRefreshToken
from app.services.authentication import CredentialResult, LoginService
from app.services.errors import AuthenticationFailedError, EmailNotVerifiedError


class FakeSessionRepository:
    def __init__(self) -> None:
        self.added = []

    def add(self, entity):  # type: ignore[no-untyped-def]
        self.added.append(entity)
        return entity


class FakeUnitOfWork:
    def __init__(self, *, flush_error: Exception | None = None) -> None:
        self.user_sessions = FakeSessionRepository()
        self.session_refresh_tokens = FakeSessionRepository()
        self.flush_error = flush_error
        self.flush_calls = 0
        self.commit_calls = 0
        self.rollback_calls = 0

    def flush(self) -> None:
        self.flush_calls += 1
        if self.flush_error:
            raise self.flush_error
        self.user_sessions.added[-1].id = 765

    def commit(self) -> None:
        self.commit_calls += 1

    def rollback(self) -> None:
        self.rollback_calls += 1


class FakeAuthentication:
    def __init__(self, result: CredentialResult | None = None, error: Exception | None = None) -> None:
        self.result = result
        self.error = error
        self.calls: list[dict] = []

    def authenticate(self, **kwargs):  # type: ignore[no-untyped-def]
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        assert self.result is not None
        return self.result


class FakeTokenService:
    def __init__(self) -> None:
        expiry = datetime.now(UTC) + timedelta(days=30)
        self.refresh = IssuedRefreshToken(
            token="rt_" + "r" * 64,
            token_hash="a" * 64,
            expires_at=expiry,
        )
        self.access_calls: list[dict] = []

    def generate_refresh_token(self):  # type: ignore[no-untyped-def]
        return self.refresh

    def issue_access_token(self, **kwargs):  # type: ignore[no-untyped-def]
        self.access_calls.append(kwargs)
        return IssuedAccessToken(
            token="signed-access-token",
            token_type="bearer",
            expires_in=900,
            expires_at=datetime.now(UTC) + timedelta(minutes=15),
        )


def make_user(role: str = "customer"):
    return SimpleNamespace(
        id=42,
        full_name="Test User",
        email="test@example.com",
        username="testuser",
        role=role,
        email_verified_at=None,
    )


def test_customer_login_creates_session_and_commits_once() -> None:
    user = make_user("customer")
    uow = FakeUnitOfWork()
    authentication = FakeAuthentication(CredentialResult(user=user))
    tokens = FakeTokenService()
    service = LoginService(uow=uow, authentication=authentication, tokens=tokens)  # type: ignore[arg-type]

    result = service.customer_login(
        email=" TEST@example.com ",
        password="correct-password",
        user_agent="Unit Test Browser",
        ip_address="192.0.2.10",
    )

    assert result.user is user
    assert result.access_token.token == "signed-access-token"
    assert result.refresh_token.token.startswith("rt_")
    assert authentication.calls[0]["identifier"] == " TEST@example.com "
    assert authentication.calls[0]["identifier_field"] == "email"
    assert authentication.calls[0]["allowed_roles"] == {"customer"}
    assert authentication.calls[0]["commit_on_upgrade"] is False
    assert uow.flush_calls == 1
    assert uow.commit_calls == 1
    assert uow.rollback_calls == 0
    session = uow.user_sessions.added[0]
    assert session.user_id == user.id
    assert session.refresh_token_hash == tokens.refresh.token_hash
    assert session.user_agent == "Unit Test Browser"
    assert session.ip_address == "192.0.2.10"
    history = uow.session_refresh_tokens.added[0]
    assert history.session_id == 765
    assert history.token_hash == tokens.refresh.token_hash
    assert tokens.access_calls[0]["session_id"] == 765


def test_staff_login_accepts_only_staff_roles() -> None:
    user = make_user("inventory")
    uow = FakeUnitOfWork()
    authentication = FakeAuthentication(CredentialResult(user=user))
    tokens = FakeTokenService()
    service = LoginService(uow=uow, authentication=authentication, tokens=tokens)  # type: ignore[arg-type]

    service.staff_login(username="stock.manager", password="correct-password")

    call = authentication.calls[0]
    assert call["identifier_field"] == "username"
    assert call["allowed_roles"] == {"support", "inventory", "manager", "super_admin"}
    assert uow.commit_calls == 1


def test_customer_login_rolls_back_when_credentials_fail() -> None:
    uow = FakeUnitOfWork()
    authentication = FakeAuthentication(error=AuthenticationFailedError())
    service = LoginService(uow=uow, authentication=authentication, tokens=FakeTokenService())  # type: ignore[arg-type]

    with pytest.raises(AuthenticationFailedError):
        service.customer_login(email="test@example.com", password="wrong")

    assert uow.commit_calls == 0
    assert uow.rollback_calls == 1
    assert not uow.user_sessions.added


def test_login_rolls_back_if_session_flush_fails() -> None:
    uow = FakeUnitOfWork(flush_error=RuntimeError("flush failed"))
    authentication = FakeAuthentication(CredentialResult(user=make_user()))
    service = LoginService(uow=uow, authentication=authentication, tokens=FakeTokenService())  # type: ignore[arg-type]

    with pytest.raises(RuntimeError, match="flush failed"):
        service.customer_login(email="test@example.com", password="correct-password")

    assert uow.commit_calls == 0
    assert uow.rollback_calls == 1


def test_customer_login_can_require_verified_email_without_creating_a_session() -> None:
    user = make_user("customer")
    uow = FakeUnitOfWork()
    authentication = FakeAuthentication(CredentialResult(user=user))
    service = LoginService(
        uow=uow,
        authentication=authentication,
        tokens=FakeTokenService(),
        require_verified_customer_email=True,
    )  # type: ignore[arg-type]

    with pytest.raises(EmailNotVerifiedError):
        service.customer_login(email="test@example.com", password="correct-password")

    assert uow.commit_calls == 0
    assert uow.rollback_calls == 1
    assert not uow.user_sessions.added


def test_verified_customer_can_login_when_verification_is_required() -> None:
    user = make_user("customer")
    user.email_verified_at = datetime.now(UTC)
    uow = FakeUnitOfWork()
    authentication = FakeAuthentication(CredentialResult(user=user))
    service = LoginService(
        uow=uow,
        authentication=authentication,
        tokens=FakeTokenService(),
        require_verified_customer_email=True,
    )  # type: ignore[arg-type]

    result = service.customer_login(email="test@example.com", password="correct-password")
    assert result.user is user
    assert uow.commit_calls == 1
