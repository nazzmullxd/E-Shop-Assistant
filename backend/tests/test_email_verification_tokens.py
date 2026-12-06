from __future__ import annotations

from app.security.tokens import (
    generate_email_verification_token,
    hash_email_verification_token,
)


def test_email_verification_token_is_high_entropy_and_hashable():
    token = generate_email_verification_token()
    assert token.startswith("ev_")
    assert len(token) >= 32
    digest = hash_email_verification_token(token)
    assert len(digest) == 64
    assert digest != token
    assert digest == hash_email_verification_token(token)


def test_malformed_email_verification_tokens_are_rejected():
    for token in (None, "", "short", "x" * 513):
        try:
            hash_email_verification_token(token)  # type: ignore[arg-type]
        except ValueError:
            pass
        else:
            raise AssertionError("Malformed token must be rejected.")
