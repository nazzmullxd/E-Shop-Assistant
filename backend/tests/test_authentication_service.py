from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import create_autospec

import pytest

from app.repositories.identity import UserRepository
from app.security.passwords import PasswordCheck
from app.services.authentication import AuthenticationService
from app.services.errors import AuthenticationFailedError


class FakePasswordManager:
    def __init__(self, result: PasswordCheck | None = None) -> None:
        self.result = result or PasswordCheck(verified=True)
        self.burned = False

    def verify_and_update(self, password: str, encoded_hash: str) -> PasswordCheck:
        return self.result

    def burn_verification_time(self, password: str, dummy_hash: str) -> None:
        self.burned = True


def make_user(**overrides):  # type: ignore[no-untyped-def]
    values = {
        "id": 10,
        "email": "customer@example.com",
        "username": "customer10",
        "password_hash": "stored-hash",
        "role": "customer",
        "is_active": True,
        "updated_at": None,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_authentication_returns_user_for_valid_credentials() -> None:
    users = create_autospec(UserRepository, instance=True)
    user = make_user()
    users.get_by_login_identifier.return_value = user
    passwords = FakePasswordManager()

    service = AuthenticationService(users=users, passwords=passwords, commit=lambda: None)
    result = service.authenticate(identifier=" CUSTOMER@EXAMPLE.COM ", password="password")

    assert result.user is user
    assert not result.password_hash_upgraded
    users.get_by_login_identifier.assert_called_once_with("customer@example.com")


def test_unknown_user_performs_dummy_verification_and_returns_generic_error() -> None:
    users = create_autospec(UserRepository, instance=True)
    users.get_by_login_identifier.return_value = None
    passwords = FakePasswordManager()

    service = AuthenticationService(users=users, passwords=passwords, commit=lambda: None)
    with pytest.raises(AuthenticationFailedError) as error:
        service.authenticate(identifier="missing@example.com", password="password")

    assert error.value.code == "INVALID_CREDENTIALS"
    assert passwords.burned


def test_inactive_user_is_not_authenticated() -> None:
    users = create_autospec(UserRepository, instance=True)
    users.get_by_login_identifier.return_value = make_user(is_active=False)
    service = AuthenticationService(
        users=users, passwords=FakePasswordManager(), commit=lambda: None
    )

    with pytest.raises(AuthenticationFailedError):
        service.authenticate(identifier="customer@example.com", password="password")


def test_role_restriction_is_enforced_without_revealing_account_state() -> None:
    users = create_autospec(UserRepository, instance=True)
    users.get_by_login_identifier.return_value = make_user(role="customer")
    service = AuthenticationService(
        users=users, passwords=FakePasswordManager(), commit=lambda: None
    )

    with pytest.raises(AuthenticationFailedError):
        service.authenticate(
            identifier="customer@example.com",
            password="password",
            allowed_roles={"manager", "super_admin"},
        )


def test_hash_upgrade_is_committed_through_unit_of_work() -> None:
    users = create_autospec(UserRepository, instance=True)
    user = make_user()
    users.get_by_login_identifier.return_value = user
    commits: list[bool] = []
    service = AuthenticationService(
        users=users,
        passwords=FakePasswordManager(PasswordCheck(verified=True, replacement_hash="new-hash")),
        commit=lambda: commits.append(True),
    )

    result = service.authenticate(identifier="customer@example.com", password="password")

    assert result.password_hash_upgraded
    assert user.password_hash == "new-hash"
    assert commits == [True]


def test_hash_upgrade_is_not_committed_for_failed_credentials() -> None:
    users = create_autospec(UserRepository, instance=True)
    users.get_by_login_identifier.return_value = make_user()
    commits: list[bool] = []
    service = AuthenticationService(
        users=users,
        passwords=FakePasswordManager(PasswordCheck(verified=False)),
        commit=lambda: commits.append(True),
    )

    with pytest.raises(AuthenticationFailedError):
        service.authenticate(identifier="customer@example.com", password="wrong")

    assert commits == []


def test_email_identifier_uses_email_lookup_only() -> None:
    users = create_autospec(UserRepository, instance=True)
    user = make_user()
    users.get_by_email.return_value = user
    service = AuthenticationService(users=users, passwords=FakePasswordManager(), commit=lambda: None)

    result = service.authenticate(
        identifier="CUSTOMER@example.com",
        password="password",
        allowed_roles={"customer"},
        identifier_field="email",
    )

    assert result.user is user
    users.get_by_email.assert_called_once_with("customer@example.com")
    users.get_by_username.assert_not_called()
    users.get_by_login_identifier.assert_not_called()


def test_username_identifier_uses_username_lookup_only() -> None:
    users = create_autospec(UserRepository, instance=True)
    user = make_user(role="manager")
    users.get_by_username.return_value = user
    service = AuthenticationService(users=users, passwords=FakePasswordManager(), commit=lambda: None)

    result = service.authenticate(
        identifier="  Store.Manager  ",
        password="password",
        allowed_roles={"manager", "super_admin"},
        identifier_field="username",
    )

    assert result.user is user
    users.get_by_username.assert_called_once_with("store.manager")
    users.get_by_email.assert_not_called()
    users.get_by_login_identifier.assert_not_called()


def test_password_hash_upgrade_can_be_deferred_to_login_transaction() -> None:
    users = create_autospec(UserRepository, instance=True)
    user = make_user()
    users.get_by_email.return_value = user
    commits: list[bool] = []
    service = AuthenticationService(
        users=users,
        passwords=FakePasswordManager(PasswordCheck(verified=True, replacement_hash="argon2-hash")),
        commit=lambda: commits.append(True),
    )

    result = service.authenticate(
        identifier="customer@example.com",
        password="password",
        allowed_roles={"customer"},
        identifier_field="email",
        commit_on_upgrade=False,
    )

    assert result.password_hash_upgraded
    assert user.password_hash == "argon2-hash"
    assert commits == []
