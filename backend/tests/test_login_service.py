"""Credential checks and persisted-session creation form one atomic workflow."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.errors import AuthenticationFailedError, EmailNotVerifiedError
from app.models.identity import User
from app.repositories.identity import UserRepository
from app.security.passwords import PasswordCheck, PasswordManager
from app.security.tokens import IssuedAccessToken, IssuedRefreshToken, TokenService
from app.services.authentication import LoginService


def make_login(role="customer", *, verified=False, check=None, flush_error=None):
    now = datetime.now(UTC)
    user = User(
        id=42,
        full_name="Test User",
        email="test@example.com",
        username="testuser",
        role=role,
        is_active=True,
        password_hash="stored-hash",
        email_verified_at=now if verified else None,
    )
    users = Mock(spec=UserRepository)
    users.get_by_email.return_value = users.get_by_username.return_value = user
    uow = SimpleNamespace(
        users=users,
        user_sessions=Mock(),
        session_refresh_tokens=Mock(),
        audit_logs=Mock(),
        commit=Mock(),
        rollback=Mock(),
    )

    def flush():
        if flush_error:
            raise flush_error
        uow.user_sessions.add.call_args.args[0].id = 765

    uow.flush = Mock(side_effect=flush)
    passwords = Mock(spec=PasswordManager)
    passwords.verify_and_update.return_value = check or PasswordCheck(verified=True)
    tokens = Mock(spec=TokenService)
    tokens.generate_refresh_token.return_value = IssuedRefreshToken(
        token="rt_" + "r" * 64, token_hash="a" * 64, expires_at=now + timedelta(days=30)
    )
    tokens.issue_access_token.return_value = IssuedAccessToken(
        token="signed-access-token",
        token_type="bearer",
        expires_in=900,
        expires_at=now + timedelta(minutes=15),
    )
    return LoginService(uow=uow, passwords=passwords, tokens=tokens), uow, passwords, tokens, user


def test_customer_login_normalizes_email_and_commits_session_history_and_audit_once():
    service, uow, passwords, tokens, user = make_login()
    result = service.customer_login(
        email=" TEST@example.com ",
        password="correct-password",
        user_agent="Unit Test Browser",
        ip_address="192.0.2.10",
    )
    assert result.user is user and result.access_token.token == "signed-access-token"
    uow.users.get_by_email.assert_called_once_with("test@example.com")
    uow.users.get_by_username.assert_not_called()
    passwords.verify_and_update.assert_called_once_with("correct-password", "stored-hash")
    uow.commit.assert_called_once()
    uow.rollback.assert_not_called()
    session = uow.user_sessions.add.call_args.args[0]
    history = uow.session_refresh_tokens.add.call_args.args[0]
    assert session.user_id == user.id and session.ip_address == "192.0.2.10"
    assert session.user_agent == "Unit Test Browser"
    assert history.session_id == 765 and history.token_hash == session.refresh_token_hash
    assert tokens.issue_access_token.call_args.kwargs["session_id"] == 765
    assert uow.audit_logs.add.call_args.args[0].action == "auth.login.succeeded"


@pytest.mark.parametrize("role", ["support", "inventory", "manager", "super_admin"])
def test_staff_login_uses_only_username_lookup(role):
    service, uow, _, _, user = make_login(role)
    assert service.staff_login(username=" Store.Manager ", password="password").user is user
    uow.users.get_by_username.assert_called_once_with("store.manager")
    uow.users.get_by_email.assert_not_called()
    uow.commit.assert_called_once()


@pytest.mark.parametrize(
    "case", ["unknown", "inactive", "password", "wrong_customer_role", "wrong_staff_role"]
)
def test_credentials_fail_generically_without_creating_session(case):
    service, uow, passwords, _, user = make_login()
    if case == "unknown":
        uow.users.get_by_email.return_value = None
    elif case == "inactive":
        user.is_active = False
    elif case == "password":
        passwords.verify_and_update.return_value = PasswordCheck(verified=False)
    elif case == "wrong_customer_role":
        user.role = "manager"
    with pytest.raises(AuthenticationFailedError) as error:
        if case == "wrong_staff_role":
            service.staff_login(username="testuser", password="wrong")
        else:
            service.customer_login(email="test@example.com", password="wrong")
    assert error.value.code == "INVALID_CREDENTIALS"
    uow.user_sessions.add.assert_not_called()
    uow.session_refresh_tokens.add.assert_not_called()
    uow.rollback.assert_called_once()
    assert uow.audit_logs.add.call_args.args[0].action == "auth.login.failed"
    if case == "unknown":
        passwords.burn_verification_time.assert_called_once()


@pytest.mark.parametrize("email", ["", " ", "x" * 255])
def test_invalid_identifier_pays_dummy_verification_cost(email):
    service, uow, passwords, _, _ = make_login()
    with pytest.raises(AuthenticationFailedError):
        service.customer_login(email=email, password="password")
    passwords.burn_verification_time.assert_called_once()
    uow.users.get_by_email.assert_not_called()


def test_password_upgrade_is_staged_with_login_and_preserves_change_recommendation():
    service, uow, _, _, user = make_login(
        check=PasswordCheck(
            verified=True, replacement_hash="argon2-hash", needs_password_change=True
        )
    )
    result = service.customer_login(email="test@example.com", password="password")
    assert user.password_hash == "argon2-hash" and result.password_change_recommended
    uow.commit.assert_called_once()


def test_session_failure_rolls_back_the_complete_login():
    service, uow, _, _, _ = make_login(flush_error=RuntimeError("flush failed"))
    with pytest.raises(RuntimeError, match="flush failed"):
        service.customer_login(email="test@example.com", password="password")
    uow.commit.assert_not_called()
    uow.rollback.assert_called_once()


@pytest.mark.parametrize("verified", [False, True])
def test_verified_email_requirement_is_applied_before_session_creation(verified):
    service, uow, _, _, user = make_login(verified=verified)
    service.require_verified_customer_email = True
    if verified:
        assert service.customer_login(email="test@example.com", password="password").user is user
    else:
        with pytest.raises(EmailNotVerifiedError):
            service.customer_login(email="test@example.com", password="password")
        uow.user_sessions.add.assert_not_called()
        uow.rollback.assert_called_once()
