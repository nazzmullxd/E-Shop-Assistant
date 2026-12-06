from __future__ import annotations

import pytest
from pydantic import SecretStr

from app.core.config import Settings


def test_production_rejects_console_email_delivery():
    with pytest.raises(ValueError, match="Console email delivery"):
        Settings(
            _env_file=None,
            app_env="production",
            auth_jwt_secret_key=SecretStr("production-test-secret-with-more-than-32-bytes"),
            email_delivery_mode="console",
        )


def test_verified_email_requirement_needs_delivery_enabled():
    with pytest.raises(ValueError, match="cannot be disabled"):
        Settings(
            _env_file=None,
            app_env="test",
            auth_require_verified_email=True,
            email_delivery_mode="disabled",
        )


def test_production_verified_email_requires_smtp():
    with pytest.raises(ValueError, match="requires SMTP"):
        Settings(
            _env_file=None,
            app_env="production",
            auth_jwt_secret_key=SecretStr("production-test-secret-with-more-than-32-bytes"),
            auth_require_verified_email=True,
            email_delivery_mode="console",
        )


def test_smtp_requires_host_and_sender_address():
    with pytest.raises(ValueError, match="SMTP_HOST and SMTP_FROM_EMAIL"):
        Settings(_env_file=None, email_delivery_mode="smtp")


def test_production_password_recovery_requires_smtp():
    with pytest.raises(ValueError, match="requires SMTP delivery"):
        Settings(
            _env_file=None,
            app_env="production",
            auth_jwt_secret_key=SecretStr("production-test-secret-with-more-than-32-bytes"),
            email_delivery_mode="disabled",
        )


def test_password_reset_settings_have_safe_defaults():
    settings = Settings(_env_file=None)
    assert settings.password_reset_token_minutes == 30
    assert settings.password_reset_url == "http://localhost:3000/reset-password"


def test_password_reset_url_must_be_absolute_http_url():
    with pytest.raises(ValueError, match="PASSWORD_RESET_URL"):
        Settings(_env_file=None, password_reset_url="javascript:alert(1)")


def test_rate_limiting_requires_a_long_hmac_secret_when_enabled():
    with pytest.raises(ValueError, match="RATE_LIMIT_HMAC_SECRET"):
        Settings(_env_file=None, rate_limit_enabled=True)


def test_staging_requires_rate_limiting_and_a_secret():
    with pytest.raises(ValueError, match="RATE_LIMIT_ENABLED"):
        Settings(
            _env_file=None,
            app_env="staging",
            auth_jwt_secret_key=SecretStr("staging-test-jwt-secret-with-at-least-32-bytes"),
            email_delivery_mode="smtp",
            smtp_host="smtp.example.com",
            smtp_from_email="no-reply@example.com",
        )


def test_staging_accepts_configured_rate_limit_secret():
    settings = Settings(
        _env_file=None,
        app_env="staging",
        auth_jwt_secret_key=SecretStr("staging-test-jwt-secret-with-at-least-32-bytes"),
        rate_limit_enabled=True,
        rate_limit_hmac_secret=SecretStr("staging-test-rate-limit-secret-with-32-bytes"),
        email_delivery_mode="smtp",
        smtp_host="smtp.example.com",
        smtp_from_email="no-reply@example.com",
        email_outbox_enabled=True,
        email_outbox_encryption_key=SecretStr("MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY"),
    )
    assert settings.rate_limit_enabled is True


def test_email_outbox_requires_a_valid_32_byte_encryption_key():
    with pytest.raises(ValueError, match="EMAIL_OUTBOX_ENCRYPTION_KEY"):
        Settings(
            _env_file=None,
            app_env="local",
            email_delivery_mode="console",
            email_outbox_enabled=True,
            email_outbox_encryption_key=SecretStr("not-a-valid-key"),
        )


def test_staging_requires_transactional_email_outbox():
    with pytest.raises(ValueError, match="EMAIL_OUTBOX_ENABLED"):
        Settings(
            _env_file=None,
            app_env="staging",
            auth_jwt_secret_key=SecretStr("staging-test-jwt-secret-with-at-least-32-bytes"),
            rate_limit_enabled=True,
            rate_limit_hmac_secret=SecretStr("staging-test-rate-limit-secret-with-32-bytes"),
            email_delivery_mode="smtp",
            smtp_host="smtp.example.com",
            smtp_from_email="no-reply@example.com",
        )


def test_staging_smtp_requires_starttls():
    with pytest.raises(ValueError, match="requires STARTTLS"):
        Settings(
            _env_file=None,
            app_env="staging",
            auth_jwt_secret_key=SecretStr("staging-test-jwt-secret-with-at-least-32-bytes"),
            rate_limit_enabled=True,
            rate_limit_hmac_secret=SecretStr("staging-test-rate-limit-secret-with-32-bytes"),
            email_delivery_mode="smtp",
            smtp_host="smtp.example.com",
            smtp_from_email="no-reply@example.com",
            smtp_starttls=False,
            email_outbox_enabled=True,
            email_outbox_encryption_key=SecretStr("MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY"),
        )
