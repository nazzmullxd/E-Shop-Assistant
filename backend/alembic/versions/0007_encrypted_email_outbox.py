"""Add encrypted durable email outbox and worker state.

Revision ID: 0007_encrypted_email_outbox
Revises: 0006_auth_session_audit_indexes
Create Date: 2026-11-18
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0007_encrypted_email_outbox"
down_revision = "0006_auth_session_audit_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "email_outbox_messages",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("message_id", sa.String(length=160), nullable=False),
        sa.Column("purpose", sa.String(length=40), nullable=False),
        sa.Column("encrypted_payload", sa.LargeBinary(), nullable=False),
        sa.Column("payload_nonce", sa.LargeBinary(length=12), nullable=False),
        sa.Column("encryption_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("status", sa.String(length=20), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("attempt_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default=sa.text("8"), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locked_by", sa.String(length=100), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dead_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_code", sa.String(length=80), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("message_id", name="uq_email_outbox_message_id"),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'sent', 'dead')",
            name="status_allowed",
        ),
        sa.CheckConstraint(
            "purpose IN ('email_verification', 'staff_invitation', 'password_reset', 'password_changed')",
            name="purpose_allowed",
        ),
        sa.CheckConstraint("encryption_version = 1", name="encryption_version_supported"),
        sa.CheckConstraint("octet_length(payload_nonce) = 12", name="payload_nonce_length"),
        sa.CheckConstraint("attempt_count >= 0", name="attempt_count_nonnegative"),
        sa.CheckConstraint("max_attempts BETWEEN 1 AND 20", name="max_attempts_range"),
    )
    op.create_index(
        "idx_email_outbox_pending_available",
        "email_outbox_messages",
        ["available_at", "id"],
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_index(
        "idx_email_outbox_processing_lease",
        "email_outbox_messages",
        ["locked_at"],
        postgresql_where=sa.text("status = 'processing'"),
    )


def downgrade() -> None:
    raise RuntimeError(
        "The encrypted email outbox contains delivery state and one-time security messages; "
        "it cannot be downgraded automatically. Use a reviewed forward migration or restore."
    )
