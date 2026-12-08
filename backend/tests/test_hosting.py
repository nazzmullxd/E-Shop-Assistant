"""Hosted startup and configuration safety without a network or database."""

import base64
from pathlib import Path

import pytest

from app.core.config import Settings
from app.hosting_preflight import inspect_configuration, public_origin
from app.runtime import server_options


def test_port_contract_and_no_implicit_proxy_trust():
    defaults = server_options({})
    assert defaults["port"] == 8000
    assert defaults["access_log"] is False
    assert defaults["proxy_headers"] is False
    assert server_options({"PORT": "10000"})["port"] == 10000
    assert server_options({"FORWARDED_ALLOW_IPS": "10.0.0.0/24,127.0.0.1"})["proxy_headers"]


@pytest.mark.parametrize("port", ["", "0", "65536", "8000/", "-1", "１２３", "8e3"])
def test_bad_host_port_rejected(port):
    with pytest.raises(ValueError, match="PORT"):
        server_options({"PORT": port})


@pytest.mark.parametrize(
    "proxy", ["*", "0.0.0.0/0", "::/0", "proxy.example.com", "unix:/tmp/socket"]
)
def test_proxy_trust_requires_bounded_ip_network(proxy):
    with pytest.raises(ValueError, match="FORWARDED_ALLOW_IPS"):
        server_options({"FORWARDED_ALLOW_IPS": proxy})


@pytest.mark.parametrize(
    "origin",
    [
        "http://shop.example.com",
        "https://localhost",
        "https://10.0.0.1",
        "https://shop.example.com/",
        "https://shop.example.com/path",
        "https://shop.example.com?token=x",
        "https://user:secret@shop.example.com",
        "https://shop.local",
        "https://shop.example.com.",
        "https://bad host.example.com",
        "https://bad_host.example.com",
        "https://shop.invalid",
    ],
)
def test_nonpublic_or_noncanonical_frontend_rejected(origin):
    assert not public_origin(origin)


def production_settings():
    return Settings(
        _env_file=None,
        app_env="production",
        auth_jwt_secret_key="j" * 40,
        rate_limit_enabled=True,
        rate_limit_hmac_secret="r" * 40,
        email_delivery_mode="smtp",
        smtp_host="smtp.example.com",
        smtp_from_email="shop@example.com",
        email_outbox_enabled=True,
        email_outbox_encryption_key=base64.urlsafe_b64encode(b"e" * 32).decode(),
        media_storage_root=Path(__file__).resolve().parent / "media-test",
        cors_origins=["https://shop.example.com"],
        email_verification_url="https://shop.example.com/verify-email",
        password_reset_url="https://shop.example.com/reset-password",
        staff_invitation_url="https://shop.example.com/accept-staff-invitation",
        customer_email_change_url="https://shop.example.com/account/verify-email-change",
        database_url="postgresql+psycopg://test:test@database.example.com/smartstock",
    )


def test_preflight_validates_all_four_email_links_and_does_not_claim_live_readiness():
    settings = production_settings()
    # Use this platform's absolute test path; the actual persistent mount is a deployment check.
    settings.media_storage_root = settings.media_storage_root.resolve()
    checks = inspect_configuration(settings, "https://shop.example.com")
    assert all(item["status"] == "PASS" for item in checks)
    settings.staff_invitation_url = "https://other.example.com/accept-staff-invitation"
    checks = inspect_configuration(settings, "https://shop.example.com")
    assert [item["check"] for item in checks if item["status"] == "FAIL"] == [
        "STAFF_INVITATION_URL"
    ]
    assert "test:test" not in str(checks)


def test_configured_ai_requires_key_and_default_db_is_not_hosted_configuration():
    settings = production_settings()
    settings.ai_provider = "openai_compatible"
    settings.database_url = Settings(_env_file=None).database_url
    checks = inspect_configuration(settings, "https://shop.example.com")
    assert sum(item["status"] == "FAIL" for item in checks) >= 2
