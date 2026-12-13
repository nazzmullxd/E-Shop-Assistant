"""Concurrent-safe at-least-once delivery worker for the encrypted email outbox."""

from __future__ import annotations

import logging
import smtplib
import socket
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.repositories.email_outbox import ClaimedEmail, EmailOutboxRepository
from app.security.email_outbox import (
    EmailPayloadError,
    ExpiredEmailPayloadError,
    decode_encryption_key,
    decrypt_payload,
)
from app.services.email_delivery import EmailDeliveryService

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class BatchResult:
    claimed: int = 0
    sent: int = 0
    retried: int = 0
    dead: int = 0
    lease_lost: int = 0


class EmailOutboxWorker:
    """Claim, decrypt, deliver and acknowledge queued email messages."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        settings: Settings,
        worker_id: str | None = None,
        delivery: EmailDeliveryService | None = None,
    ) -> None:
        if not settings.email_outbox_enabled:
            raise RuntimeError("EMAIL_OUTBOX_ENABLED must be true before starting the worker")
        self.session_factory = session_factory
        self.settings = settings
        self.worker_id = worker_id or f"email-worker-{uuid4()}"
        self.delivery = delivery or EmailDeliveryService(settings)
        self.encryption_key = decode_encryption_key(settings)

    def _claim(self) -> list[ClaimedEmail]:
        session = self.session_factory()
        try:
            repository = EmailOutboxRepository(session)
            messages = repository.claim_due(
                worker_id=self.worker_id,
                limit=self.settings.email_outbox_batch_size,
                lease_seconds=self.settings.email_outbox_lease_seconds,
            )
            session.commit()
            return messages
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    @staticmethod
    def _error_code(exc: Exception) -> tuple[str, bool]:
        if isinstance(exc, ExpiredEmailPayloadError):
            return "email_link_expired", True
        if isinstance(exc, EmailPayloadError):
            return "payload_invalid", True
        if isinstance(exc, smtplib.SMTPRecipientsRefused):
            return "smtp_recipient_rejected", True
        if isinstance(exc, smtplib.SMTPResponseException):
            code = int(getattr(exc, "smtp_code", 0) or 0)
            return (
                ("smtp_permanent_rejection", True)
                if code >= 500
                else ("smtp_temporary_rejection", False)
            )
        if isinstance(exc, (TimeoutError, socket.timeout)):
            return "smtp_timeout", False
        if isinstance(exc, smtplib.SMTPException):
            return "smtp_error", False
        if isinstance(exc, OSError):
            return "transport_error", False
        return "delivery_error", False

    def _acknowledge_sent(self, message: ClaimedEmail) -> bool:
        session = self.session_factory()
        try:
            changed = EmailOutboxRepository(session).mark_sent(
                message_id=message.id,
                worker_id=self.worker_id,
            )
            session.commit()
            return changed
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def _record_failure(self, message: ClaimedEmail, exc: Exception) -> str | None:
        error_code, permanent = self._error_code(exc)
        exponential = 30 * (2 ** max(message.attempt_count - 1, 0))
        delay = min(exponential, self.settings.email_outbox_max_backoff_seconds)
        session = self.session_factory()
        try:
            status = EmailOutboxRepository(session).mark_failed(
                message_id=message.id,
                worker_id=self.worker_id,
                error_code=error_code,
                retry_delay_seconds=delay,
                permanent=permanent,
            )
            session.commit()
            return status
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def process_batch(self) -> BatchResult:
        messages = self._claim()
        sent = retried = dead = lease_lost = 0
        for message in messages:
            try:
                payload = decrypt_payload(
                    message.encrypted_payload,
                    message.payload_nonce,
                    key=self.encryption_key,
                    version=message.encryption_version,
                )
                if payload["template"] != message.purpose:
                    raise EmailPayloadError("Outbox purpose does not match encrypted template")
                expiry = payload.get("expires_at")
                if expiry is not None and datetime.fromisoformat(expiry) <= datetime.now(UTC):
                    raise ExpiredEmailPayloadError("One-time email link expired before delivery")
                self.delivery.deliver_outbox_payload(payload, message_id=message.message_id)
                if self._acknowledge_sent(message):
                    sent += 1
                else:
                    lease_lost += 1
                    logger.warning(
                        "Email outbox lease was lost before acknowledgement; row_id=%s", message.id
                    )
            except Exception as exc:  # noqa: BLE001 - worker must persist retry/dead-letter state
                status = self._record_failure(message, exc)
                if status == "dead":
                    dead += 1
                    logger.error(
                        "Email outbox message moved to dead-letter state; row_id=%s error_code=%s",
                        message.id,
                        self._error_code(exc)[0],
                    )
                elif status == "pending":
                    retried += 1
                    logger.warning(
                        (
                            "Email outbox delivery failed and was scheduled for retry; "
                            "row_id=%s error_code=%s"
                        ),
                        message.id,
                        self._error_code(exc)[0],
                    )
                else:
                    lease_lost += 1
                    logger.warning(
                        "Email outbox failure could not update its lease; row_id=%s", message.id
                    )
        return BatchResult(
            claimed=len(messages),
            sent=sent,
            retried=retried,
            dead=dead,
            lease_lost=lease_lost,
        )

    def run_forever(self, *, poll_seconds: float | None = None) -> None:
        interval = poll_seconds or self.settings.email_outbox_poll_seconds
        logger.info("Email outbox worker started; worker_id=%s", self.worker_id)
        while True:
            result = self.process_batch()
            if result.claimed:
                logger.info(
                    (
                        "Email outbox batch finished; claimed=%s sent=%s retried=%s "
                        "dead=%s lease_lost=%s"
                    ),
                    result.claimed,
                    result.sent,
                    result.retried,
                    result.dead,
                    result.lease_lost,
                )
            else:
                time.sleep(interval)
