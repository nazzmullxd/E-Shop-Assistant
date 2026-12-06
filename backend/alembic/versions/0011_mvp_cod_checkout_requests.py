"""MVP Part 03: durable COD checkout request receipts.

Revision ID: 0011_mvp_cod_checkout_requests
Revises: 0010_inventory_operation_requests
"""
from alembic import op
import sqlalchemy as sa

revision = "0011_mvp_cod_checkout_requests"
down_revision = "0010_inventory_operation_requests"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_table(
        "checkout_requests",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("customer_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("order_id", sa.BigInteger(), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("customer_id", "idempotency_key", name="uq_checkout_requests_customer_key"),
        sa.CheckConstraint("LENGTH(idempotency_key) BETWEEN 8 AND 128", name=op.f("ck_checkout_requests_idempotency_key_length")),
        sa.CheckConstraint("LENGTH(request_hash) = 64", name=op.f("ck_checkout_requests_request_hash_length")),
    )
    op.create_index("idx_checkout_requests_created", "checkout_requests", ["created_at"])

def downgrade() -> None:
    raise RuntimeError("COD checkout idempotency receipts are order-integrity records; review a forward migration instead.")
