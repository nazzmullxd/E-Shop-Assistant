"""Transactional claiming and state transitions for outbound email messages."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from app.models.email_outbox import EmailOutboxMessage
from app.repositories.base import BaseRepository


@dataclass(frozen=True, slots=True)
class ClaimedEmail:
    id: int
    message_id: str
    purpose: str
    encrypted_payload: bytes
    payload_nonce: bytes
    encryption_version: int
    attempt_count: int
    max_attempts: int


class EmailOutboxRepository(BaseRepository[EmailOutboxMessage]):
    """Repository methods use row locks; transaction control remains with caller."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, EmailOutboxMessage)

    def claim_due(
        self,
        *,
        worker_id: str,
        limit: int,
        now: datetime | None = None,
        lease_seconds: int = 300,
    ) -> list[ClaimedEmail]:
        """Claim due rows with SKIP LOCKED and recover expired processing leases."""
        current = now or datetime.now(UTC)
        stale_before = current - timedelta(seconds=lease_seconds)
        statement = (
            select(EmailOutboxMessage)
            .where(
                or_(
                    and_(
                        EmailOutboxMessage.status == "pending",
                        EmailOutboxMessage.available_at <= current,
                    ),
                    and_(
                        EmailOutboxMessage.status == "processing",
                        EmailOutboxMessage.locked_at <= stale_before,
                    ),
                )
            )
            .order_by(EmailOutboxMessage.available_at.asc(), EmailOutboxMessage.id.asc())
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        rows = list(self.session.scalars(statement).all())
        claimed: list[ClaimedEmail] = []
        for row in rows:
            if row.attempt_count >= row.max_attempts:
                # A worker may have crashed while holding its final lease. Do not
                # exceed the configured attempt budget when reclaiming that row.
                row.status = "dead"
                row.dead_at = current
                row.last_error_code = "worker_lease_exhausted"
                row.locked_at = None
                row.locked_by = None
                row.updated_at = current
                continue
            row.status = "processing"
            row.locked_at = current
            row.locked_by = worker_id
            row.attempt_count += 1
            row.updated_at = current
            claimed.append(
                ClaimedEmail(
                    id=row.id,
                    message_id=row.message_id,
                    purpose=row.purpose,
                    encrypted_payload=bytes(row.encrypted_payload),
                    payload_nonce=bytes(row.payload_nonce),
                    encryption_version=row.encryption_version,
                    attempt_count=row.attempt_count,
                    max_attempts=row.max_attempts,
                )
            )
        self.session.flush()
        return claimed

    def mark_sent(
        self,
        *,
        message_id: int,
        worker_id: str,
        now: datetime | None = None,
    ) -> bool:
        current = now or datetime.now(UTC)
        result = self.session.execute(
            update(EmailOutboxMessage)
            .where(
                EmailOutboxMessage.id == message_id,
                EmailOutboxMessage.status == "processing",
                EmailOutboxMessage.locked_by == worker_id,
            )
            .values(
                status="sent",
                sent_at=current,
                locked_at=None,
                locked_by=None,
                last_error_code=None,
                updated_at=current,
            )
        )
        return bool(result.rowcount)

    def mark_failed(
        self,
        *,
        message_id: int,
        worker_id: str,
        error_code: str,
        retry_delay_seconds: int,
        now: datetime | None = None,
        permanent: bool = False,
    ) -> str | None:
        """Schedule retry or move to dead-letter state; return new status."""
        current = now or datetime.now(UTC)
        row = self.session.scalar(
            select(EmailOutboxMessage)
            .where(
                EmailOutboxMessage.id == message_id,
                EmailOutboxMessage.status == "processing",
                EmailOutboxMessage.locked_by == worker_id,
            )
            .with_for_update()
        )
        if row is None:
            return None

        dead = permanent or row.attempt_count >= row.max_attempts
        row.status = "dead" if dead else "pending"
        row.last_error_code = error_code[:80]
        row.dead_at = current if dead else None
        row.available_at = current + timedelta(seconds=retry_delay_seconds) if not dead else current
        row.locked_at = None
        row.locked_by = None
        row.updated_at = current
        self.session.flush()
        return row.status
