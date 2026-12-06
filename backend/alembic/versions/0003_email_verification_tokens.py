"""Add one-time customer email-verification tokens.

Revision ID: 0003_email_verification_tokens
Revises: 0002_refresh_token_history
Create Date: 2026-11-17
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0003_email_verification_tokens"
down_revision = "0002_refresh_token_history"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "email_verification_tokens",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True, nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("token_hash", sa.CHAR(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="CASCADE",
            name="fk_email_verification_tokens_user_id_users",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_email_verification_tokens"),
        sa.UniqueConstraint("token_hash", name="uq_email_verification_tokens_token_hash"),
    )
    op.create_index(
        "idx_email_verification_user_created",
        "email_verification_tokens",
        ["user_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "idx_email_verification_expiry",
        "email_verification_tokens",
        ["expires_at"],
        unique=False,
        postgresql_where=sa.text("used_at IS NULL"),
    )


def downgrade() -> None:
    raise RuntimeError(
        "Email-verification token records are security evidence. Automatic downgrade "
        "is blocked; use a reviewed forward migration or restore a verified backup."
    )
