"""Add one-time customer email-change requests and email templates.

Revision ID: 0008_customer_email_change_requests
Revises: 0007_encrypted_email_outbox
Create Date: 2026-11-18
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0008_customer_email_change_requests"
down_revision = "0007_encrypted_email_outbox"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "customer_email_change_requests",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "user_id",
            sa.BigInteger(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("requested_email", sa.String(length=254), nullable=False),
        sa.Column("token_hash", sa.CHAR(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("token_hash", name="uq_customer_email_change_token_hash"),
        sa.CheckConstraint(
            "NOT (consumed_at IS NOT NULL AND revoked_at IS NOT NULL)",
            name="consumed_or_revoked_not_both",
        ),
    )
    op.create_index(
        "idx_customer_email_change_user_created",
        "customer_email_change_requests",
        ["user_id", "created_at"],
    )
    op.create_index(
        "idx_customer_email_change_expiry",
        "customer_email_change_requests",
        ["expires_at"],
        postgresql_where=sa.text("consumed_at IS NULL AND revoked_at IS NULL"),
    )
    op.create_index(
        "uq_customer_email_change_pending_user",
        "customer_email_change_requests",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("consumed_at IS NULL AND revoked_at IS NULL"),
    )
    op.create_index(
        "uq_customer_email_change_pending_email",
        "customer_email_change_requests",
        [sa.text("LOWER(BTRIM(requested_email))")],
        unique=True,
        postgresql_where=sa.text("consumed_at IS NULL AND revoked_at IS NULL"),
    )

    op.drop_constraint(
        op.f("ck_email_outbox_messages_purpose_allowed"),
        "email_outbox_messages",
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_email_outbox_messages_purpose_allowed"),
        "email_outbox_messages",
        "purpose IN ('email_verification', 'staff_invitation', 'password_reset', "
        "'password_changed', 'customer_email_change', 'customer_email_changed')",
    )


def downgrade() -> None:
    raise RuntimeError(
        "Customer email-change requests and queued security notifications are audit/security "
        "evidence. Use a reviewed forward migration or restore instead of automatic downgrade."
    )
