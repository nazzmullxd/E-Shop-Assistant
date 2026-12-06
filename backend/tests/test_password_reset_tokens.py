from __future__ import annotations

import re

import pytest

from app.security.tokens import (
    generate_password_reset_token,
    hash_password_reset_token,
)


def test_generated_password_reset_token_is_opaque_and_prefixed():
    token = generate_password_reset_token()
    assert token.startswith("pr_")
    assert len(token) >= 60
    assert re.fullmatch(r"pr_[A-Za-z0-9_-]+", token)


def test_hash_is_deterministic_sha256_hex_and_does_not_return_raw_token():
    token = generate_password_reset_token()
    digest = hash_password_reset_token(token)
    assert digest == hash_password_reset_token(token)
    assert len(digest) == 64
    assert digest != token
    assert re.fullmatch(r"[0-9a-f]{64}", digest)


@pytest.mark.parametrize("token", [None, "", "short", "x" * 513, 123])
def test_hash_rejects_malformed_tokens(token):
    with pytest.raises(ValueError):
        hash_password_reset_token(token)  # type: ignore[arg-type]
