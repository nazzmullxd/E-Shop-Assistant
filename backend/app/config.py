"""Typed application settings loaded from environment variables."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ENV_FILE = BACKEND_ROOT / ".env"


class Settings(BaseSettings):
    """Runtime settings for the eShop Assistant API."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_ENV_FILE,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        validate_default=True,
    )

    app_name: str = "SmartStock API"
    app_env: Literal["local", "development", "test", "staging", "production"] = "local"
    app_debug: bool = False
    api_v1_prefix: str = "/api/v1"
    store_currency_code: str = "BDT"
    media_storage_root: Path = BACKEND_ROOT / "media-store"

    database_url: SecretStr = SecretStr(
        "postgresql+psycopg://postgres:CHANGE_ME@127.0.0.1:5432/eshop_assistant"
    )
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_connect_timeout: int = 5

    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]
    log_level: str = "INFO"
    auth_allow_legacy_plaintext_passwords: bool = False
    auth_jwt_secret_key: SecretStr = SecretStr("")
    auth_jwt_algorithm: Literal["HS256"] = "HS256"
    auth_jwt_issuer: str = "eshop-assistant-api"
    auth_jwt_audience: str = "eshop-assistant"
    auth_access_token_minutes: int = Field(default=15, ge=1, le=60)
    auth_refresh_token_days: int = Field(default=30, ge=1, le=90)
    auth_refresh_cookie_name: str = Field(
        default="eshop_refresh", min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_]+$"
    )
    auth_require_verified_email: bool = False
    rate_limit_enabled: bool = False
    rate_limit_hmac_secret: SecretStr = SecretStr("")
    email_verification_token_hours: int = Field(default=24, ge=1, le=168)
    email_verification_url: str = "http://localhost:3000/verify-email"
    staff_invitation_token_hours: int = Field(default=48, ge=1, le=168)
    staff_invitation_url: str = "http://localhost:3000/accept-staff-invitation"
    password_reset_token_minutes: int = Field(default=30, ge=5, le=120)
    password_reset_url: str = "http://localhost:3000/reset-password"
    customer_email_change_token_minutes: int = Field(default=30, ge=5, le=120)
    customer_email_change_url: str = "http://localhost:3000/account/verify-email-change"
    email_delivery_mode: Literal["console", "smtp", "disabled"] = "disabled"
    email_outbox_enabled: bool = False
    email_outbox_encryption_key: SecretStr = SecretStr("")
    email_outbox_batch_size: int = Field(default=20, ge=1, le=100)
    email_outbox_max_attempts: int = Field(default=8, ge=1, le=20)
    email_outbox_lease_seconds: int = Field(default=300, ge=30, le=3600)
    email_outbox_poll_seconds: float = Field(default=5.0, ge=0.5, le=300.0)
    email_outbox_max_backoff_seconds: int = Field(default=21600, ge=60, le=86400)
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr = SecretStr("")
    smtp_from_email: str | None = None
    smtp_from_name: str = "eShop Assistant"
    smtp_starttls: bool = True
    smtp_timeout_seconds: int = Field(default=10, ge=1, le=60)

    # Customer shopping assistant. External generation is opt-in; when disabled
    # or unconfigured, the API returns a deterministic catalog/knowledge-grounded reply.
    ai_provider: Literal["disabled", "openai_compatible"] = "disabled"
    ai_api_key: SecretStr = SecretStr("")
    ai_base_url: str = "https://api.openai.com/v1"
    ai_model: str = Field(default="gpt-4.1-mini", min_length=1, max_length=120)
    ai_timeout_seconds: int = Field(default=8, ge=2, le=30)
    ai_max_output_tokens: int = Field(default=350, ge=80, le=800)
    ai_max_message_chars: int = Field(default=1200, ge=20, le=1200)
    ai_max_requests_per_hour: int = Field(default=8, ge=1, le=1000)
    ai_max_requests_per_day: int = Field(default=30, ge=1, le=10000)
    ai_history_context_messages: int = Field(default=8, ge=2, le=20)
    ai_max_messages_per_conversation: int = Field(default=200, ge=10, le=1000)
    ai_max_conversations_per_customer: int = Field(default=50, ge=1, le=500)

    @field_validator("api_v1_prefix")
    @classmethod
    def validate_api_prefix(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized.startswith("/"):
            normalized = f"/{normalized}"
        if normalized != "/":
            normalized = normalized.rstrip("/")
        return normalized

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> object:
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                parsed = json.loads(raw)
                if not isinstance(parsed, list):
                    raise ValueError("CORS_ORIGINS JSON value must be a list")
                return parsed
            return [origin.strip() for origin in raw.split(",") if origin.strip()]
        return value

    @field_validator("store_currency_code")
    @classmethod
    def normalize_currency_code(cls, value: str) -> str:
        normalized = value.strip().upper()
        if len(normalized) != 3 or not normalized.isalpha():
            raise ValueError("STORE_CURRENCY_CODE must be a three-letter currency code")
        return normalized

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        normalized = value.strip().upper()
        allowed = {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}
        if normalized not in allowed:
            raise ValueError(f"LOG_LEVEL must be one of: {', '.join(sorted(allowed))}")
        return normalized

    @model_validator(mode="after")
    def validate_runtime_safety(self) -> Settings:
        if self.ai_max_requests_per_hour > self.ai_max_requests_per_day:
            raise ValueError("AI_MAX_REQUESTS_PER_HOUR cannot exceed AI_MAX_REQUESTS_PER_DAY")
        if not self.ai_base_url.startswith(("http://", "https://")):
            raise ValueError("AI_BASE_URL must be an absolute HTTP(S) URL")
        if self.app_env in {"staging", "production"} and self.ai_provider == "openai_compatible":
            if not self.ai_base_url.startswith("https://"):
                raise ValueError("AI_BASE_URL must use HTTPS in staging/production")
        if self.app_env in {"staging", "production"} and not self.media_storage_root.is_absolute():
            raise ValueError("MEDIA_STORAGE_ROOT must be absolute in staging/production")
        if self.app_env == "production" and self.app_debug:
            raise ValueError("APP_DEBUG must be false in production")
        if "*" in self.cors_origins:
            raise ValueError("CORS_ORIGINS must list explicit origins; wildcard is not allowed")
        if not self.auth_jwt_issuer.strip():
            raise ValueError("AUTH_JWT_ISSUER must not be empty")
        if not self.auth_jwt_audience.strip():
            raise ValueError("AUTH_JWT_AUDIENCE must not be empty")
        if not self.email_verification_url.startswith(("http://", "https://")):
            raise ValueError("EMAIL_VERIFICATION_URL must be an absolute HTTP(S) URL")
        if not self.staff_invitation_url.startswith(("http://", "https://")):
            raise ValueError("STAFF_INVITATION_URL must be an absolute HTTP(S) URL")
        if not self.password_reset_url.startswith(("http://", "https://")):
            raise ValueError("PASSWORD_RESET_URL must be an absolute HTTP(S) URL")
        if not self.customer_email_change_url.startswith(("http://", "https://")):
            raise ValueError("CUSTOMER_EMAIL_CHANGE_URL must be an absolute HTTP(S) URL")
        if self.email_outbox_enabled:
            if self.email_delivery_mode == "disabled":
                raise ValueError(
                    "EMAIL_DELIVERY_MODE cannot be disabled when the email outbox is enabled"
                )
            outbox_key = self.email_outbox_encryption_key.get_secret_value().strip()
            if not outbox_key:
                raise ValueError(
                    "EMAIL_OUTBOX_ENCRYPTION_KEY is required when the email outbox is enabled"
                )
            try:
                import base64

                decoded_key = base64.b64decode(
                    outbox_key + "=" * (-len(outbox_key) % 4),
                    altchars=b"-_",
                    validate=True,
                )
            except Exception as exc:
                raise ValueError(
                    "EMAIL_OUTBOX_ENCRYPTION_KEY must be URL-safe base64 encoding of "
                    "32 random bytes"
                ) from exc
            if len(decoded_key) != 32:
                raise ValueError("EMAIL_OUTBOX_ENCRYPTION_KEY must decode to exactly 32 bytes")
        if self.email_delivery_mode == "smtp":
            if not self.smtp_host or not self.smtp_from_email:
                raise ValueError("SMTP_HOST and SMTP_FROM_EMAIL are required for SMTP delivery")
            if self.smtp_username and not self.smtp_password.get_secret_value():
                raise ValueError("SMTP_PASSWORD is required when SMTP_USERNAME is configured")
        if (
            self.app_env == "production"
            and self.auth_require_verified_email
            and self.email_delivery_mode != "smtp"
        ):
            raise ValueError("Production verified-email enforcement requires SMTP delivery")
        if (
            self.app_env in {"staging", "production"}
            and self.email_delivery_mode == "smtp"
            and not self.smtp_starttls
        ):
            raise ValueError("Staging/production SMTP delivery requires STARTTLS")
        if self.auth_require_verified_email and self.email_delivery_mode == "disabled":
            raise ValueError("Email delivery cannot be disabled when verified email is required")
        if self.app_env == "production" and self.email_delivery_mode == "console":
            raise ValueError("Console email delivery is prohibited in production")
        if self.app_env in {"staging", "production"}:
            jwt_secret = self.auth_jwt_secret_key.get_secret_value().encode("utf-8")
            if len(jwt_secret) < 32:
                raise ValueError(
                    "AUTH_JWT_SECRET_KEY must contain at least 32 bytes in staging/production"
                )
        if self.app_env in {"staging", "production"} and self.email_delivery_mode != "smtp":
            raise ValueError("Staging/production password recovery requires SMTP delivery")
        if self.app_env in {"staging", "production"} and not self.rate_limit_enabled:
            raise ValueError("RATE_LIMIT_ENABLED must be true in staging/production")
        if self.app_env in {"staging", "production"} and not self.email_outbox_enabled:
            raise ValueError("EMAIL_OUTBOX_ENABLED must be true in staging/production")
        if self.rate_limit_enabled:
            rate_limit_secret = self.rate_limit_hmac_secret.get_secret_value().encode("utf-8")
            if len(rate_limit_secret) < 32:
                raise ValueError(
                    "RATE_LIMIT_HMAC_SECRET must contain at least 32 bytes when rate "
                    "limiting is enabled"
                )
        return self

    @property
    def docs_enabled(self) -> bool:
        """Expose interactive API documentation outside production."""
        return self.app_env in {"local", "development", "test"}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
