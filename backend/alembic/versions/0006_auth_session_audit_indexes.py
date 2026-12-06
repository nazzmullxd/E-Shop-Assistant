"""Index authentication audit events and actor history.

Revision ID: 0006_auth_session_audit_indexes
Revises: 0005_auth_rate_limit_buckets
Create Date: 2026-11-18
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0006_auth_session_audit_indexes"
down_revision = "0005_auth_rate_limit_buckets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "idx_audit_logs_action_created",
        "audit_logs",
        ["action", sa.text("created_at DESC")],
    )
    op.create_index(
        "idx_audit_logs_actor_created",
        "audit_logs",
        ["actor_user_id", sa.text("created_at DESC")],
    )


def downgrade() -> None:
    op.drop_index("idx_audit_logs_actor_created", table_name="audit_logs")
    op.drop_index("idx_audit_logs_action_created", table_name="audit_logs")
