from __future__ import annotations

import pytest
from pydantic import SecretStr

from app.config import Settings
from app.services.email_delivery import EmailDeliveryDisabledError, EmailDeliveryService


def test_console_email_delivery_logs_verification_link(caplog):
    settings = Settings(
        _env_file=None,
        app_env="test",
        email_delivery_mode="console",
        email_verification_url="http://localhost:3000/verify-email?source=registration",
    )
    EmailDeliveryService(settings).deliver_outbox_payload(
        {
            "template": "email_verification",
            "recipient": "customer@example.com",
            "token": "ev_" + "t" * 64,
        },
        message_id="<delivery-test@example.com>",
    )
    assert "Development email verification link" in caplog.text
    assert "source=registration" in caplog.text
    assert "token=ev_" in caplog.text


def test_disabled_email_delivery_does_not_log_raw_token(caplog):
    settings = Settings(_env_file=None, app_env="test", email_delivery_mode="disabled")
    with pytest.raises(EmailDeliveryDisabledError):
        EmailDeliveryService(settings).deliver_outbox_payload(
            {
                "template": "email_verification",
                "recipient": "customer@example.com",
                "token": "ev_" + "t" * 64,
            },
            message_id="<disabled-test@example.com>",
        )
    assert "ev_" not in caplog.text


def test_smtp_delivery_builds_message_and_uses_starttls(monkeypatch):
    captured = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            captured["connection"] = (host, port, timeout)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            captured["ehlo"] = captured.get("ehlo", 0) + 1

        def starttls(self, context=None):
            captured["starttls"] = True
            captured["tls_context"] = context

        def login(self, username, password):
            captured["login"] = (username, password)

        def send_message(self, message):
            captured["message"] = message

    monkeypatch.setattr("app.services.email_delivery.smtplib.SMTP", FakeSMTP)
    settings = Settings(
        _env_file=None,
        app_env="test",
        email_delivery_mode="smtp",
        smtp_host="smtp.example.com",
        smtp_port=587,
        smtp_username="mailer",
        smtp_password=SecretStr("mail-secret"),
        smtp_from_email="no-reply@example.com",
        smtp_starttls=True,
    )
    EmailDeliveryService(settings).deliver_outbox_payload(
        {
            "template": "email_verification",
            "recipient": "customer@example.com",
            "token": "ev_" + "t" * 64,
        },
        message_id="<delivery-test@example.com>",
    )
    assert captured["connection"] == ("smtp.example.com", 587, 10)
    assert captured["starttls"] is True
    assert captured["ehlo"] == 2
    assert captured["tls_context"].check_hostname is True
    assert captured["login"] == ("mailer", "mail-secret")
    assert captured["message"]["To"] == "customer@example.com"
    assert captured["message"]["Date"] is not None
    assert captured["message"]["Message-ID"] is not None
    assert "token=ev_" in captured["message"].get_content()


def test_console_password_reset_delivery_logs_reset_link(caplog):
    settings = Settings(
        _env_file=None,
        app_env="test",
        email_delivery_mode="console",
        password_reset_url="http://localhost:3000/reset-password?source=security",
        password_reset_token_minutes=45,
    )
    EmailDeliveryService(settings).deliver_outbox_payload(
        {
            "template": "password_reset",
            "recipient": "customer@example.com",
            "token": "pr_" + "r" * 64,
        },
        message_id="<delivery-test@example.com>",
    )
    assert "Development password reset link" in caplog.text
    assert "source=security" in caplog.text
    assert "token=pr_" in caplog.text


def test_password_changed_notice_does_not_include_reset_token(caplog):
    settings = Settings(_env_file=None, app_env="test", email_delivery_mode="console")
    EmailDeliveryService(settings).deliver_outbox_payload(
        {"template": "password_changed", "recipient": "customer@example.com", "token": None},
        message_id="<delivery-test@example.com>",
    )
    assert "password changed notification" in caplog.text
    assert "token=" not in caplog.text


def test_smtp_password_reset_email_uses_configured_reset_url(monkeypatch):
    captured = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            captured["connection"] = (host, port, timeout)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            captured["ehlo"] = captured.get("ehlo", 0) + 1

        def starttls(self, context=None):
            captured["starttls"] = True
            captured["tls_context"] = context

        def login(self, username, password):
            captured["login"] = (username, password)

        def send_message(self, message):
            captured["message"] = message

    monkeypatch.setattr("app.services.email_delivery.smtplib.SMTP", FakeSMTP)
    settings = Settings(
        _env_file=None,
        app_env="test",
        email_delivery_mode="smtp",
        password_reset_url="https://shop.example.com/reset-password",
        smtp_host="smtp.example.com",
        smtp_port=587,
        smtp_username="mailer",
        smtp_password=SecretStr("mail-secret"),
        smtp_from_email="no-reply@example.com",
        smtp_starttls=True,
    )
    EmailDeliveryService(settings).deliver_outbox_payload(
        {
            "template": "password_reset",
            "recipient": "customer@example.com",
            "token": "pr_" + "r" * 64,
        },
        message_id="<delivery-test@example.com>",
    )
    assert captured["starttls"] is True
    assert captured["message"]["Subject"] == "Reset your eShop Assistant password"
    assert "https://shop.example.com/reset-password?token=pr_" in captured["message"].get_content()
    assert "30 minutes" in captured["message"].get_content()


def test_console_staff_invitation_delivery_logs_one_time_setup_link(caplog):
    settings = Settings(
        _env_file=None,
        app_env="test",
        email_delivery_mode="console",
        staff_invitation_url="http://localhost:3000/accept-staff-invitation?source=team",
        staff_invitation_token_hours=36,
    )
    EmailDeliveryService(settings).deliver_outbox_payload(
        {
            "template": "staff_invitation",
            "recipient": "staff@example.com",
            "token": "ev_" + "s" * 64,
        },
        message_id="<delivery-test@example.com>",
    )
    assert "Development staff invitation link" in caplog.text
    assert "source=team" in caplog.text
    assert "token=ev_" in caplog.text


def test_smtp_staff_invitation_email_uses_configured_invitation_url(monkeypatch):
    captured = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            captured["connection"] = (host, port, timeout)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            captured["ehlo"] = captured.get("ehlo", 0) + 1

        def starttls(self, context=None):
            captured["starttls"] = True
            captured["tls_context"] = context

        def send_message(self, message):
            captured["message"] = message

    monkeypatch.setattr("app.services.email_delivery.smtplib.SMTP", FakeSMTP)
    settings = Settings(
        _env_file=None,
        app_env="test",
        email_delivery_mode="smtp",
        staff_invitation_url="https://shop.example.com/accept-staff-invitation",
        staff_invitation_token_hours=48,
        smtp_host="smtp.example.com",
        smtp_from_email="no-reply@example.com",
        smtp_starttls=True,
    )
    EmailDeliveryService(settings).deliver_outbox_payload(
        {
            "template": "staff_invitation",
            "recipient": "staff@example.com",
            "token": "ev_" + "s" * 64,
        },
        message_id="<delivery-test@example.com>",
    )
    assert captured["starttls"] is True
    assert captured["message"]["Subject"] == "You're invited to eShop Assistant"
    assert (
        "https://shop.example.com/accept-staff-invitation?token=ev_"
        in captured["message"].get_content()
    )
    assert "48 hours" in captured["message"].get_content()


def test_email_headers_reject_line_break_injection():
    settings = Settings(_env_file=None, app_env="test", email_delivery_mode="disabled")
    service = EmailDeliveryService(settings)
    try:
        service._message(
            recipient="customer@example.com\r\nBcc: attacker@example.com",
            subject="Test",
            body="Hello",
        )
    except ValueError as exc:
        assert "line breaks" in str(exc)
    else:
        raise AssertionError("Email header line breaks must be rejected.")


def test_smtp_probe_sends_non_secret_configuration_message(monkeypatch):
    from app.services.email_delivery import EmailDeliveryService

    settings = Settings(
        _env_file=None,
        app_env="test",
        email_delivery_mode="smtp",
        smtp_host="smtp.example.com",
        smtp_from_email="no-reply@example.com",
    )
    delivery = EmailDeliveryService(settings)
    captured = []
    monkeypatch.setattr(delivery, "_send_smtp", lambda message: captured.append(message))
    delivery.send_test_message("controlled@example.com")
    assert len(captured) == 1
    assert captured[0]["To"] == "controlled@example.com"
    assert "configuration test" in captured[0]["Subject"].lower()
    assert "ev_" not in captured[0].get_content()
    assert "pr_" not in captured[0].get_content()
    assert "si_" not in captured[0].get_content()


def test_customer_email_change_verification_email_uses_configured_url_and_expiry(monkeypatch):
    captured = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            pass

        def starttls(self, context=None):
            pass

        def send_message(self, message):
            captured["message"] = message

    monkeypatch.setattr("app.services.email_delivery.smtplib.SMTP", FakeSMTP)
    settings = Settings(
        _env_file=None,
        app_env="test",
        email_delivery_mode="smtp",
        customer_email_change_url="https://shop.example.com/account/verify-email-change?source=profile",
        customer_email_change_token_minutes=45,
        smtp_host="smtp.example.com",
        smtp_from_email="no-reply@example.com",
    )
    service = EmailDeliveryService(settings)
    service.deliver_outbox_payload(
        {
            "template": "customer_email_change",
            "recipient": "new@example.com",
            "token": "ec_" + "x" * 64,
            "expires_at": None,
        },
        message_id="<email-change-test@example.com>",
    )
    message = captured["message"]
    assert message["Subject"] == "Confirm your new eShop Assistant email address"
    assert (
        "https://shop.example.com/account/verify-email-change?source=profile&token=ec_"
        in message.get_content()
    )
    assert "45 minutes" in message.get_content()


def test_customer_email_changed_notice_contains_no_token(caplog):
    settings = Settings(_env_file=None, app_env="test", email_delivery_mode="console")
    EmailDeliveryService(settings).deliver_outbox_payload(
        {
            "template": "customer_email_changed",
            "recipient": "old@example.com",
            "token": None,
            "expires_at": None,
        },
        message_id="<email-changed-test@example.com>",
    )
    assert "customer email changed notification" in caplog.text
    assert "token=" not in caplog.text
