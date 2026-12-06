"""Create explicit delivery-zone coverage rules for exact address checks.

Revision ID: 0009_delivery_zone_coverages
Revises: 0008_customer_email_change_requests
Create Date: 2026-11-18
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0009_delivery_zone_coverages"
down_revision = "0008_customer_email_change_requests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "delivery_zone_coverages",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "delivery_zone_id", sa.BigInteger(),
            sa.ForeignKey("delivery_zones.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("city_key", sa.String(length=100), nullable=False),
        sa.Column("area_key", sa.String(length=120), nullable=True),
        sa.Column("postal_code_key", sa.String(length=20), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("LENGTH(TRIM(city_key)) > 0", name=op.f("ck_delivery_zone_coverages_city_required")),
        sa.CheckConstraint("area_key IS NULL OR LENGTH(TRIM(area_key)) > 0", name=op.f("ck_delivery_zone_coverages_area_nonempty")),
        sa.CheckConstraint("postal_code_key IS NULL OR LENGTH(TRIM(postal_code_key)) > 0", name=op.f("ck_delivery_zone_coverages_postal_nonempty")),
    )
    op.create_index(
        "idx_delivery_zone_coverages_city_active", "delivery_zone_coverages",
        ["city_key", "is_active"],
    )
    op.create_index(
        "idx_delivery_zone_coverages_zone", "delivery_zone_coverages", ["delivery_zone_id"],
    )
    op.create_index(
        "uq_delivery_zone_coverages_rule", "delivery_zone_coverages",
        ["delivery_zone_id", "city_key", sa.text("COALESCE(area_key, '')"), sa.text("COALESCE(postal_code_key, '')")],
        unique=True,
    )


def downgrade() -> None:
    raise RuntimeError(
        "Delivery coverage rules define serviceability policy. Use a reviewed forward "
        "migration or restore instead of deleting delivery configuration automatically."
    )
