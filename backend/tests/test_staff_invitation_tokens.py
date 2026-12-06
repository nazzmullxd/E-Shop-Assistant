from __future__ import annotations

import pytest

from app.security.tokens import (
    generate_staff_invitation_token,
    hash_staff_invitation_token,
)


def test_staff_invitation_token_is_high_entropy_and_hashable():
    token = generate_staff_invitation_token()
    assert token.startswith("si_")
    assert len(token) >= 32
    digest = hash_staff_invitation_token(token)
    assert len(digest) == 64
    assert digest != token
    assert digest == hash_staff_invitation_token(token)


@pytest.mark.parametrize("token", [None, "", "short", "x" * 513])
def test_malformed_staff_invitation_tokens_are_rejected(token):
    with pytest.raises(ValueError):
        hash_staff_invitation_token(token)  # type: ignore[arg-type]
