"""MVP Part 07: customer-owned AI conversations and usage limits.

Revision ID: 0012_customer_ai_conversations
Revises: 0011_mvp_cod_checkout_requests
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0012_customer_ai_conversations"
down_revision = "0011_mvp_cod_checkout_requests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_conversations",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("customer_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("last_message_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index(
        "idx_ai_conversations_customer_activity", "ai_conversations",
        ["customer_id", sa.text("last_message_at DESC")],
    )
    op.create_table(
        "ai_conversation_messages",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("conversation_id", sa.BigInteger(), sa.ForeignKey("ai_conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(length=12), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("role IN ('user', 'assistant')", name=op.f("ck_ai_conversation_messages_role_allowed")),
    )
    op.create_index(
        "idx_ai_conversation_messages_conversation_created", "ai_conversation_messages",
        ["conversation_id", "created_at", "id"],
    )
    op.create_table(
        "customer_ai_usage",
        sa.Column("customer_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("day_bucket", sa.Date(), nullable=False),
        sa.Column("daily_requests", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("hour_bucket", sa.DateTime(timezone=True), nullable=False),
        sa.Column("hourly_requests", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("daily_requests >= 0", name=op.f("ck_customer_ai_usage_daily_requests_nonnegative")),
        sa.CheckConstraint("hourly_requests >= 0", name=op.f("ck_customer_ai_usage_hourly_requests_nonnegative")),
    )


def downgrade() -> None:
    raise RuntimeError(
        "Customer AI conversation transcripts and usage counters are privacy/security evidence; "
        "use a reviewed forward migration or explicit data-retention procedure."
    )
