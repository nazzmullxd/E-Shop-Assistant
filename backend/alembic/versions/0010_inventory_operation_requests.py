"""Persist inventory receipt retry keys with the committed ledger transaction.

Revision ID: 0010_inventory_operation_requests
Revises: 0009_delivery_zone_coverages
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0010_inventory_operation_requests"
down_revision = "0009_delivery_zone_coverages"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_table(
        "inventory_operation_requests",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("actor_user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("operation_type", sa.String(40), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("batch_id", sa.BigInteger(), sa.ForeignKey("inventory_batches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("movement_id", sa.BigInteger(), sa.ForeignKey("inventory_movements.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("response_data", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("actor_user_id", "operation_type", "idempotency_key", name="uq_inventory_operation_actor_type_key"),
        sa.CheckConstraint("LENGTH(request_hash) = 64", name=op.f("ck_inventory_operation_requests_request_hash_length")),
        sa.CheckConstraint("LENGTH(idempotency_key) BETWEEN 8 AND 128", name=op.f("ck_inventory_operation_requests_idempotency_key_length")),
    )
    op.create_index("idx_inventory_operation_created", "inventory_operation_requests", ["created_at"])

def downgrade() -> None:
    raise RuntimeError("Inventory retry records protect financial and stock integrity. Use a reviewed forward migration or restore.")
