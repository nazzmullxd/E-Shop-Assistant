"""SMTP/console transport and rendering for encrypted email-outbox messages."""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.core.config import Settings

logger = logging.getLogger(__name__)


class EmailDeliveryError(RuntimeError):
    """Raised when a message cannot be delivered and should be retried."""


class EmailDeliveryDisabledError(EmailDeliveryError):
    """Raised when a queued message is processed while delivery is disabled."""


class EmailDeliveryService:
    """Render supported transactional templates and deliver them through SMTP."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @staticmethod
    def _build_link(base_url: str, token: str) -> str:
        parts = urlsplit(base_url)
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
        query["token"] = token
        return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))

    def _message(
        self,
        *,
        recipient: str,
        subject: str,
        body: str,
        message_id: str | None = None,
    ) -> EmailMessage:
        message = EmailMessage()
        message["Subject"] = subject
        sender = self.settings.smtp_from_email or "no-reply@example.invalid"
        header_values = (recipient, sender, self.settings.smtp_from_name)
        if any("\r" in value or "\n" in value for value in header_values):
            raise ValueError("Email header values must not contain line breaks.")
        message["From"] = formataddr((self.settings.smtp_from_name, sender))
        message["To"] = recipient
        message["Date"] = formatdate(localtime=False, usegmt=True)
        sender_domain = sender.rsplit("@", 1)[-1] if "@" in sender else None
        message["Message-ID"] = message_id or make_msgid(domain=sender_domain)
        message.set_content(body)
        return message

    def _send_smtp(self, message: EmailMessage) -> None:
        if not self.settings.smtp_host or not self.settings.smtp_from_email:
            raise EmailDeliveryError("SMTP transport is not configured")
        with smtplib.SMTP(
            self.settings.smtp_host,
            self.settings.smtp_port,
            timeout=self.settings.smtp_timeout_seconds,
        ) as client:
            client.ehlo()
            if self.settings.smtp_starttls:
                client.starttls(context=ssl.create_default_context())
                client.ehlo()
            if self.settings.smtp_username:
                client.login(
                    self.settings.smtp_username,
                    self.settings.smtp_password.get_secret_value(),
                )
            client.send_message(message)

    def _deliver(
        self,
        message: EmailMessage,
        *,
        purpose: str,
        recipient: str,
        link: str | None = None,
    ) -> None:
        """Legacy best-effort helper retained for compatibility in isolated tests."""
        mode = self.settings.email_delivery_mode
        if mode == "disabled":
            logger.warning("Email delivery is disabled; %s message was not sent.", purpose)
            return
        if mode == "console":
            if self.settings.app_env not in {"local", "development", "test"}:
                logger.error("Console email delivery is prohibited outside development.")
                return
            if link:
                logger.info("Development %s link for %s: %s", purpose, recipient, link)
            else:
                logger.info("Development %s notification prepared for %s.", purpose, recipient)
            return
        try:
            self._send_smtp(message)
        except (OSError, smtplib.SMTPException, EmailDeliveryError):
            logger.exception("%s email delivery failed.", purpose)

    def _render_outbox_payload(self, payload: dict[str, Any], *, message_id: str) -> tuple[EmailMessage, str, str | None]:
        template = payload["template"]
        recipient = payload["recipient"]
        token = payload.get("token")
        link: str | None = None

        if template == "email_verification":
            link = self._build_link(self.settings.email_verification_url, token)
            subject = "Verify your eShop Assistant email address"
            body = (
                "Please verify your eShop Assistant email address by opening this link:\n\n"
                f"{link}\n\nThis link expires in {self.settings.email_verification_token_hours} hours. "
                "If you did not create this account, you can ignore this message."
            )
            purpose = "email verification"
        elif template == "staff_invitation":
            link = self._build_link(self.settings.staff_invitation_url, token)
            subject = "You're invited to eShop Assistant"
            body = (
                "A Super Admin has created a staff account for you in eShop Assistant. "
                "Open the invitation link below to verify your email address and choose "
                f"your password:\n\n{link}\n\nThis invitation expires in "
                f"{self.settings.staff_invitation_token_hours} hours and can only be used once. "
                "If you were not expecting this invitation, contact the store administrator."
            )
            purpose = "staff invitation"
        elif template == "password_reset":
            link = self._build_link(self.settings.password_reset_url, token)
            subject = "Reset your eShop Assistant password"
            body = (
                "A password reset was requested for your eShop Assistant account. "
                "If you made this request, open the following link to choose a new password:\n\n"
                f"{link}\n\nThis link expires in {self.settings.password_reset_token_minutes} minutes "
                "and can only be used once. If you did not request a password reset, ignore this "
                "email. Your current password will remain unchanged."
            )
            purpose = "password reset"
        elif template == "password_changed":
            subject = "Your eShop Assistant password was changed"
            body = (
                "The password for your eShop Assistant account has been changed. "
                "All existing sessions were signed out. If you did not make this change, "
                "contact support immediately."
            )
            purpose = "password changed"
        elif template == "customer_email_change":
            link = self._build_link(self.settings.customer_email_change_url, token)
            subject = "Confirm your new eShop Assistant email address"
            body = (
                "A request was made to change the email address on your eShop Assistant account. "
                "To confirm that you control this address, open the link below while signed in "
                "to your account:\n\n"
                f"{link}\n\nThis link expires in "
                f"{self.settings.customer_email_change_token_minutes} minutes and can only be used once. "
                "Your account email will not change unless verification succeeds. "
                "If you did not make this request, you can ignore this message and contact support."
            )
            purpose = "customer email change verification"
        elif template == "customer_email_changed":
            subject = "Your eShop Assistant account email was changed"
            body = (
                "The email address associated with your eShop Assistant account has been changed. "
                "If you did not authorize this change, contact support immediately and secure your account."
            )
            purpose = "customer email changed"
        else:
            raise ValueError("Unsupported email outbox template")

        message = self._message(
            recipient=recipient,
            subject=subject,
            body=body,
            message_id=message_id,
        )
        return message, purpose, link

    def deliver_outbox_payload(self, payload: dict[str, Any], *, message_id: str) -> None:
        """Deliver a previously decrypted outbox payload; failures propagate to retry logic."""
        message, purpose, link = self._render_outbox_payload(payload, message_id=message_id)
        mode = self.settings.email_delivery_mode
        if mode == "disabled":
            raise EmailDeliveryDisabledError("Email delivery is disabled")
        if mode == "console":
            if self.settings.app_env not in {"local", "development", "test"}:
                raise EmailDeliveryDisabledError("Console email delivery is prohibited outside development")
            if link:
                logger.info("Development %s link for %s: %s", purpose, payload["recipient"], link)
            else:
                logger.info("Development %s notification prepared for %s.", purpose, payload["recipient"])
            return
        self._send_smtp(message)

    def send_test_message(self, recipient: str) -> None:
        """Send an explicit non-secret SMTP configuration probe to one recipient."""
        if self.settings.email_delivery_mode != "smtp":
            raise EmailDeliveryDisabledError("SMTP probe requires EMAIL_DELIVERY_MODE=smtp")
        message = self._message(
            recipient=recipient,
            subject="eShop Assistant SMTP configuration test",
            body=(
                "This is a configuration test from eShop Assistant. "
                "No account token, password or customer data is included."
            ),
        )
        self._send_smtp(message)

    # Compatibility helpers for local unit tests and any isolated maintenance code.
    # Application flows enqueue messages transactionally and do not call these directly.
    def send_verification_email(self, recipient: str, token: str) -> None:
        message, purpose, link = self._render_outbox_payload(
            {"template": "email_verification", "recipient": recipient, "token": token},
            message_id=make_msgid(),
        )
        self._deliver(message, purpose=purpose, recipient=recipient, link=link)

    def send_staff_invitation_email(self, recipient: str, token: str) -> None:
        message, purpose, link = self._render_outbox_payload(
            {"template": "staff_invitation", "recipient": recipient, "token": token},
            message_id=make_msgid(),
        )
        self._deliver(message, purpose=purpose, recipient=recipient, link=link)

    def send_password_reset_email(self, recipient: str, token: str) -> None:
        message, purpose, link = self._render_outbox_payload(
            {"template": "password_reset", "recipient": recipient, "token": token},
            message_id=make_msgid(),
        )
        self._deliver(message, purpose=purpose, recipient=recipient, link=link)

    def send_password_changed_notice(self, recipient: str) -> None:
        message, purpose, link = self._render_outbox_payload(
            {"template": "password_changed", "recipient": recipient, "token": None},
            message_id=make_msgid(),
        )
        self._deliver(message, purpose=purpose, recipient=recipient, link=link)
