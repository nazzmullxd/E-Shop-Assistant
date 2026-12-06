"""Add refresh-token history for rotation and replay detection.

Revision ID: 0002_refresh_token_history
Revises: 0001_phase4_baseline
Create Date: 2026-11-17
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0002_refresh_token_history"
down_revision = "0001_phase4_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_session_refresh_tokens",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True, nullable=False),
        sa.Column("session_id", sa.BigInteger(), nullable=False),
        sa.Column("token_hash", sa.CHAR(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["session_id"], ["user_sessions.id"], ondelete="CASCADE",
            name="fk_user_session_refresh_tokens_session_id_user_sessions",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_user_session_refresh_tokens"),
        sa.UniqueConstraint("token_hash", name="uq_user_session_refresh_tokens_token_hash"),
    )
    op.create_index(
        "idx_user_session_refresh_tokens_session_created",
        "user_session_refresh_tokens",
        ["session_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "idx_user_session_refresh_tokens_consumed",
        "user_session_refresh_tokens",
        ["consumed_at"],
        unique=False,
        postgresql_where=sa.text("consumed_at IS NOT NULL"),
    )
    # Existing active sessions have one current hash. Backfill it so users do
    # not have to sign in again when refresh rotation is deployed.
    op.execute(
        sa.text(
            """
            INSERT INTO user_session_refresh_tokens
                (session_id, token_hash, expires_at, consumed_at, created_at)
            SELECT id, refresh_token_hash, expires_at, NULL, created_at
            FROM user_sessions
            ON CONFLICT (token_hash) DO NOTHING
            """
        )
    )


def downgrade() -> None:
    raise RuntimeError(
        "Refresh-token history is security evidence. Automatic downgrade is blocked; "
        "use a reviewed forward migration or restore a verified database backup."
    )
