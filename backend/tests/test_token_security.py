from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt
import pytest
from pydantic import SecretStr

from app.config import Settings
from app.security import tokens as token_primitives
from app.security.tokens import (
    InvalidAccessTokenError,
    TokenConfigurationError,
    TokenService,
    hash_refresh_token,
)

TEST_SECRET = "test-only-signing-secret-with-at-least-64-bytes-for-HMAC-tests"


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        auth_jwt_secret_key=SecretStr(TEST_SECRET),
        auth_jwt_issuer="test-eshop-api",
        auth_jwt_audience="test-eshop-client",
        auth_access_token_minutes=15,
        auth_refresh_token_days=30,
    )


@pytest.fixture
def tokens(settings: Settings) -> TokenService:
    return TokenService(settings)


def test_issue_and_decode_access_token_round_trip(tokens: TokenService) -> None:
    issued = tokens.issue_access_token(user_id=42, role="manager", session_id=901)

    claims = tokens.decode_access_token(issued.token)

    assert issued.token_type == "bearer"
    assert issued.expires_in == 900
    assert claims.user_id == 42
    assert claims.role == "manager"
    assert claims.session_id == 901
    assert claims.token_id
    assert claims.expires_at > claims.issued_at


def test_access_token_contains_only_required_identity_claims(tokens: TokenService) -> None:
    issued = tokens.issue_access_token(user_id=7, role="customer", session_id=12)
    payload = jwt.decode(
        issued.token,
        TEST_SECRET,
        algorithms=["HS256"],
        audience="test-eshop-client",
        issuer="test-eshop-api",
    )

    assert payload["sub"] == "7"
    assert payload["sid"] == "12"
    assert payload["role"] == "customer"
    assert payload["token_use"] == "access"
    assert "email" not in payload
    assert "password" not in payload


def test_rejects_expired_access_token(tokens: TokenService) -> None:
    issued = tokens.issue_access_token(
        user_id=1,
        role="customer",
        session_id=1,
        now=datetime.now(UTC) - timedelta(hours=2),
    )

    with pytest.raises(InvalidAccessTokenError):
        tokens.decode_access_token(issued.token)


def test_rejects_tampered_access_token(tokens: TokenService) -> None:
    issued = tokens.issue_access_token(user_id=1, role="customer", session_id=1)
    tampered = issued.token[:-2] + ("aa" if issued.token[-2:] != "aa" else "bb")

    with pytest.raises(InvalidAccessTokenError):
        tokens.decode_access_token(tampered)


def test_rejects_wrong_issuer_and_audience(tokens: TokenService) -> None:
    payload = {
        "iss": "another-issuer",
        "aud": "test-eshop-client",
        "sub": "1",
        "sid": "1",
        "role": "customer",
        "jti": "test-jti",
        "token_use": "access",
        "iat": int(datetime.now(UTC).timestamp()),
        "nbf": int(datetime.now(UTC).timestamp()),
        "exp": int((datetime.now(UTC) + timedelta(minutes=5)).timestamp()),
    }
    wrong_issuer = jwt.encode(payload, TEST_SECRET, algorithm="HS256")

    with pytest.raises(InvalidAccessTokenError):
        tokens.decode_access_token(wrong_issuer)

    payload["iss"] = "test-eshop-api"
    payload["aud"] = "another-client"
    wrong_audience = jwt.encode(payload, TEST_SECRET, algorithm="HS256")
    with pytest.raises(InvalidAccessTokenError):
        tokens.decode_access_token(wrong_audience)


def test_rejects_different_signing_algorithm(tokens: TokenService) -> None:
    now = int(datetime.now(UTC).timestamp())
    payload = {
        "iss": "test-eshop-api",
        "aud": "test-eshop-client",
        "sub": "1",
        "sid": "1",
        "role": "customer",
        "jti": "test-jti",
        "token_use": "access",
        "iat": now,
        "nbf": now,
        "exp": now + 300,
    }
    token = jwt.encode(payload, TEST_SECRET, algorithm="HS384")

    with pytest.raises(InvalidAccessTokenError):
        tokens.decode_access_token(token)


def test_rejects_refresh_purpose_token(tokens: TokenService) -> None:
    now = int(datetime.now(UTC).timestamp())
    payload = {
        "iss": "test-eshop-api",
        "aud": "test-eshop-client",
        "sub": "1",
        "sid": "1",
        "role": "customer",
        "jti": "test-jti",
        "token_use": "refresh",
        "iat": now,
        "nbf": now,
        "exp": now + 300,
    }
    token = jwt.encode(payload, TEST_SECRET, algorithm="HS256")

    with pytest.raises(InvalidAccessTokenError):
        tokens.decode_access_token(token)


def test_rejects_invalid_issue_arguments(tokens: TokenService) -> None:
    with pytest.raises(ValueError):
        tokens.issue_access_token(user_id=0, role="customer", session_id=1)
    with pytest.raises(ValueError):
        tokens.issue_access_token(user_id=1, role="customer", session_id=0)
    with pytest.raises(ValueError):
        tokens.issue_access_token(user_id=1, role="unknown", session_id=1)
    with pytest.raises(ValueError):
        tokens.issue_access_token(
            user_id=1,
            role="customer",
            session_id=1,
            now=datetime(2026, 1, 1),
        )


def test_token_service_requires_strong_secret() -> None:
    weak = Settings(_env_file=None, app_env="test", auth_jwt_secret_key=SecretStr("short"))

    with pytest.raises(TokenConfigurationError):
        TokenService(weak)


def test_refresh_tokens_are_random_and_only_hash_is_persisted(tokens: TokenService) -> None:
    first = tokens.generate_refresh_token()
    second = tokens.generate_refresh_token()

    assert first.token != second.token
    assert first.token_hash == hash_refresh_token(first.token)
    assert len(first.token_hash) == 64
    assert first.token_hash != first.token
    assert second.token_hash != first.token_hash
    assert first.expires_at > datetime.now(UTC)


def test_refresh_token_hash_is_deterministic_and_changes_with_input() -> None:
    raw = "rt_" + "a" * 60
    digest = hash_refresh_token(raw)

    assert digest == hash_refresh_token(raw)
    assert hash_refresh_token(raw + "x") != digest


def test_hash_refresh_token_rejects_bad_input() -> None:
    with pytest.raises(ValueError):
        hash_refresh_token("")
    with pytest.raises(ValueError):
        hash_refresh_token("too-short")
    with pytest.raises(ValueError):
        hash_refresh_token("x" * 513)


def test_refresh_expiry_uses_configured_lifetime(tokens: TokenService) -> None:
    now = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)
    refresh = tokens.generate_refresh_token(now=now)

    assert refresh.expires_at == now + timedelta(days=30)


def test_staging_and_production_require_strong_jwt_secret() -> None:
    for environment in ("staging", "production"):
        with pytest.raises(ValueError, match="AUTH_JWT_SECRET_KEY"):
            Settings(
                _env_file=None,
                app_env=environment,
                auth_jwt_secret_key=SecretStr("short"),
            )


def test_token_lifetime_configuration_is_bounded() -> None:
    with pytest.raises(ValueError):
        Settings(_env_file=None, auth_access_token_minutes=0)
    with pytest.raises(ValueError):
        Settings(_env_file=None, auth_access_token_minutes=61)
    with pytest.raises(ValueError):
        Settings(_env_file=None, auth_refresh_token_days=0)
    with pytest.raises(ValueError):
        Settings(_env_file=None, auth_refresh_token_days=91)


def test_only_hs256_is_accepted_as_configured_algorithm() -> None:
    with pytest.raises(ValueError):
        Settings(_env_file=None, auth_jwt_algorithm="HS384")


@pytest.mark.parametrize(
    "prefix, generate, digest, purpose",
    [
        (
            "ev",
            token_primitives.generate_email_verification_token,
            token_primitives.hash_email_verification_token,
            "Verification",
        ),
        (
            "pr",
            token_primitives.generate_password_reset_token,
            token_primitives.hash_password_reset_token,
            "Password reset",
        ),
        (
            "si",
            token_primitives.generate_staff_invitation_token,
            token_primitives.hash_staff_invitation_token,
            "Staff invitation",
        ),
        (
            "ec",
            token_primitives.generate_customer_email_change_token,
            token_primitives.hash_customer_email_change_token,
            "Email-change",
        ),
    ],
)
def test_consolidated_opaque_tokens_preserve_existing_digest_and_boundaries(
    prefix, generate, digest, purpose
):
    import hashlib

    token = generate()
    assert token.startswith(prefix + "_") and len(token) == 67
    for raw in (token, "x" * 32, "x" * 512, "é" * 32):
        assert digest(raw) == hashlib.sha256(raw.encode("utf-8")).hexdigest()
    with pytest.raises(ValueError, match=f"{purpose} token has an invalid length"):
        digest("x" * 513)
    with pytest.raises(ValueError, match=f"{purpose} token is malformed"):
        digest("\ud800" * 32)
