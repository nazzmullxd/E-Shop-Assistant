"""Add shared PostgreSQL-backed authentication rate-limit buckets.

Revision ID: 0005_auth_rate_limit_buckets
Revises: 0004_staff_invitations
Create Date: 2026-11-18
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0005_auth_rate_limit_buckets"
down_revision = "0004_staff_invitations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "auth_rate_limit_buckets",
        sa.Column("key_digest", sa.CHAR(length=64), nullable=False),
        sa.Column("scope", sa.String(length=80), nullable=False),
        sa.Column("hit_count", sa.Integer(), nullable=False),
        sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("hit_count > 0", name="hit_count_positive"),
        sa.PrimaryKeyConstraint("key_digest", name="pk_auth_rate_limit_buckets"),
    )
    op.create_index("idx_auth_rate_limit_buckets_expiry", "auth_rate_limit_buckets", ["expires_at"])
    op.create_index(
        "idx_auth_rate_limit_buckets_scope_updated",
        "auth_rate_limit_buckets",
        ["scope", "updated_at"],
    )


def downgrade() -> None:
    raise RuntimeError(
        "Rate-limit counters are security evidence. Automatic downgrade is blocked; "
        "use a reviewed forward migration or restore a verified database backup."
    )
