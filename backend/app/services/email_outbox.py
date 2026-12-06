"""Create encrypted outbox rows inside the caller's business transaction."""

from __future__ import annotations

from datetime import UTC, datetime
from email.utils import make_msgid

from app.core.config import Settings
from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.models.email_outbox import EmailOutboxMessage
from app.security.email_outbox import decode_encryption_key, encrypt_payload


class EmailOutboxService:
    """Stage email payloads in the same Unit of Work as token/account changes."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._key: bytes | None = None

    def enqueue(
        self,
        uow: SqlAlchemyUnitOfWork,
        *,
        template: str,
        recipient: str,
        token: str | None = None,
        expires_at: datetime | None = None,
    ) -> EmailOutboxMessage | None:
        if not self.settings.email_outbox_enabled or self.settings.email_delivery_mode == "disabled":
            return None
        if template not in {
            "email_verification",
            "staff_invitation",
            "password_reset",
            "password_changed",
            "customer_email_change",
            "customer_email_changed",
        }:
            raise ValueError("Unsupported email outbox template")
        if not recipient or "\r" in recipient or "\n" in recipient:
            raise ValueError("Invalid email recipient")
        if template in {"password_changed", "customer_email_changed"} and token is not None:
            raise ValueError("Notification template must not contain a token")
        if template not in {"password_changed", "customer_email_changed"} and not token:
            raise ValueError("A one-time token is required for this email template")

        if self._key is None:
            self._key = decode_encryption_key(self.settings)
        payload = {
            "template": template,
            "recipient": recipient,
            "token": token,
            "expires_at": expires_at.isoformat() if expires_at is not None else None,
        }
        ciphertext, nonce = encrypt_payload(payload, key=self._key)
        message_id = make_msgid(domain="outbox.eshop-assistant")
        now = datetime.now(UTC)
        row = EmailOutboxMessage(
            message_id=message_id,
            purpose=template,
            encrypted_payload=ciphertext,
            payload_nonce=nonce,
            encryption_version=1,
            status="pending",
            attempt_count=0,
            max_attempts=self.settings.email_outbox_max_attempts,
            available_at=now,
            created_at=now,
            updated_at=now,
        )
        uow.email_outbox.add(row)
        return row
