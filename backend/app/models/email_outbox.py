"""Encrypted, durable outbound-email queue ORM mapping."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Identity,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import DateTime

from app.db.base import Base


class EmailOutboxMessage(Base):
    """Encrypted email payload waiting for delivery or retry.

    Recipient addresses and one-time tokens exist only inside the authenticated
    ciphertext. The plaintext purpose/status columns are operational metadata.
    """

    __tablename__ = "email_outbox_messages"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'processing', 'sent', 'dead')",
            name="status_allowed",
        ),
        CheckConstraint(
            (
                "purpose IN ('email_verification', 'staff_invitation', 'password_reset', "
                "'password_changed', 'customer_email_change', 'customer_email_changed')"
            ),
            name="purpose_allowed",
        ),
        CheckConstraint("encryption_version = 1", name="encryption_version_supported"),
        CheckConstraint("octet_length(payload_nonce) = 12", name="payload_nonce_length"),
        CheckConstraint("attempt_count >= 0", name="attempt_count_nonnegative"),
        CheckConstraint("max_attempts BETWEEN 1 AND 20", name="max_attempts_range"),
        UniqueConstraint("message_id", name="uq_email_outbox_message_id"),
        Index(
            "idx_email_outbox_pending_available",
            "available_at",
            "id",
            postgresql_where=text("status = 'pending'"),
        ),
        Index(
            "idx_email_outbox_processing_lease",
            "locked_at",
            postgresql_where=text("status = 'processing'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    message_id: Mapped[str] = mapped_column(String(160), nullable=False)
    purpose: Mapped[str] = mapped_column(String(40), nullable=False)
    encrypted_payload: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    payload_nonce: Mapped[bytes] = mapped_column(LargeBinary(12), nullable=False)
    encryption_version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1")
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'pending'")
    )
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("8"))
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locked_by: Mapped[str | None] = mapped_column(String(100))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dead_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
