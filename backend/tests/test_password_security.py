from __future__ import annotations

import sys
from types import ModuleType

import pytest
from argon2 import PasswordHasher
from argon2.low_level import Type

from app.security.passwords import PasswordManager, PasswordPolicyError


def test_new_passwords_are_hashed_with_argon2id() -> None:
    manager = PasswordManager()
    encoded = manager.hash_password("correct-horse-battery-42")

    assert encoded.startswith("$argon2id$")
    assert manager.verify_and_update("correct-horse-battery-42", encoded).verified
    assert not manager.verify_and_update("incorrect-password", encoded).verified


def test_new_password_policy_enforces_minimum_and_maximum() -> None:
    manager = PasswordManager()

    with pytest.raises(PasswordPolicyError, match="at least"):
        manager.hash_password("short")
    with pytest.raises(PasswordPolicyError, match="not exceed"):
        manager.hash_password("x" * 129)


def test_argon2_hash_is_upgraded_when_parameters_change() -> None:
    old_hasher = PasswordHasher(
        time_cost=1, memory_cost=1024, parallelism=1, hash_len=32, salt_len=16, type=Type.ID
    )
    old_hash = old_hasher.hash("correct-horse-battery-42")
    manager = PasswordManager()

    result = manager.verify_and_update("correct-horse-battery-42", old_hash)

    assert result.verified
    assert result.replacement_hash is not None
    assert result.replacement_hash.startswith("$argon2id$")
    assert result.replacement_hash != old_hash


def test_php_bcrypt_hash_is_verified_and_upgraded(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, bytes] = {}

    def fake_checkpw(password: bytes, encoded_hash: bytes) -> bool:
        captured["password"] = password
        captured["hash"] = encoded_hash
        return True

    fake_bcrypt = ModuleType("bcrypt")
    fake_bcrypt.checkpw = fake_checkpw  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "bcrypt", fake_bcrypt)

    manager = PasswordManager()
    result = manager.verify_and_update("legacy-password-123", "$2y$12$" + "a" * 53)

    assert result.verified
    assert result.replacement_hash is not None
    assert result.replacement_hash.startswith("$argon2id$")
    assert captured["password"] == b"legacy-password-123"
    assert captured["hash"].startswith(b"$2b$")


def test_legacy_bcrypt_over_72_bytes_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    called = False

    def fake_checkpw(password: bytes, encoded_hash: bytes) -> bool:
        nonlocal called
        called = True
        return True

    fake_bcrypt = ModuleType("bcrypt")
    fake_bcrypt.checkpw = fake_checkpw  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "bcrypt", fake_bcrypt)

    result = PasswordManager().verify_and_update("x" * 73, "$2b$12$" + "a" * 53)

    assert not result.verified
    assert not called


def test_legacy_plaintext_is_disabled_by_default() -> None:
    result = PasswordManager().verify_and_update("old-password", "old-password")
    assert not result.verified


def test_opt_in_legacy_plaintext_is_upgraded(monkeypatch: pytest.MonkeyPatch) -> None:
    manager = PasswordManager(allow_legacy_plaintext=True)
    result = manager.verify_and_update("old-password", "old-password")

    assert result.verified
    assert result.replacement_hash is not None
    assert result.replacement_hash.startswith("$argon2id$")
    assert result.needs_password_change


def test_dummy_hash_matches_default_password_hasher_policy() -> None:
    from argon2 import extract_parameters

    from app.services.authentication import _dummy_password_hash

    dummy = _dummy_password_hash()
    actual = PasswordManager().hash_password("correct-horse-battery-42")
    assert extract_parameters(dummy) == extract_parameters(actual)
    assert _dummy_password_hash() == dummy
