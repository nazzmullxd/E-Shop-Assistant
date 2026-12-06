"""Read-only mappings for PostgreSQL views (excluded from Alembic table metadata)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import BigInteger, Column, Numeric, Table
from sqlalchemy.orm import DeclarativeBase, Mapped
from sqlalchemy.types import Date


class _ViewBase(DeclarativeBase):
    """Separate metadata prevents Alembic treating database views as tables."""


class VariantInventoryAvailability(_ViewBase):
    """Read-only projection of batch stock less active inventory reservations."""

    __table__ = Table(
        "variant_inventory_availability",
        _ViewBase.metadata,
        Column("variant_id", BigInteger, primary_key=True),
        Column("available_quantity", Numeric(12, 3), nullable=False),
        Column("quarantined_quantity", Numeric(12, 3), nullable=False),
        Column("expired_unreconciled_quantity", Numeric(12, 3), nullable=False),
        Column("next_expiry_date", Date, nullable=True),
    )

    variant_id: Mapped[int]
    available_quantity: Mapped[Decimal]
    quarantined_quantity: Mapped[Decimal]
    expired_unreconciled_quantity: Mapped[Decimal]
    next_expiry_date: Mapped[date | None]
