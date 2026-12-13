"""Batch inventory, stock movements, order allocations and reservations."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Date, DateTime

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.catalog import ProductVariant


class InventoryBatch(Base):
    __tablename__ = "inventory_batches"
    __table_args__ = (
        CheckConstraint("received_quantity > 0", name="received_quantity_positive"),
        CheckConstraint("remaining_quantity >= 0", name="remaining_quantity_nonnegative"),
        CheckConstraint(
            "remaining_quantity <= received_quantity", name="remaining_not_above_received"
        ),
        CheckConstraint(
            "status IN ('available', 'quarantined', 'expired', 'closed')", name="status_allowed"
        ),
        UniqueConstraint("id", "variant_id", name="uq_inventory_batches_id_variant"),
        Index(
            "uq_inventory_batch_code",
            "variant_id",
            "batch_code",
            unique=True,
            postgresql_where=text("batch_code IS NOT NULL AND BTRIM(batch_code) <> ''"),
        ),
        Index("idx_inventory_batches_variant_status_expiry", "variant_id", "status", "expiry_date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    variant_id: Mapped[int] = mapped_column(
        ForeignKey("product_variants.id", ondelete="RESTRICT"), nullable=False
    )
    batch_code: Mapped[str | None] = mapped_column(String(100))
    received_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    remaining_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    expiry_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'available'")
    )
    supplier_reference: Mapped[str | None] = mapped_column(String(150))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    variant: Mapped[ProductVariant] = relationship(back_populates="batches")


class InventoryMovement(Base):
    __tablename__ = "inventory_movements"
    __table_args__ = (
        CheckConstraint("quantity_delta <> 0", name="quantity_delta_nonzero"),
        CheckConstraint("quantity_after >= 0", name="quantity_after_nonnegative"),
        CheckConstraint(
            (
                "movement_type IN ('opening_balance', 'receipt', 'sale', "
                "'adjustment_in', 'adjustment_out', 'cancellation_return', "
                "'return_received', 'damage', 'expiry_writeoff')"
            ),
            name="movement_type_allowed",
        ),
        CheckConstraint(
            (
                "(movement_type IN ('opening_balance', 'receipt', 'adjustment_in', "
                "'cancellation_return', 'return_received') AND quantity_delta > 0) OR "
                "(movement_type IN ('sale', 'adjustment_out', 'damage', "
                "'expiry_writeoff') AND quantity_delta < 0)"
            ),
            name="movement_direction_matches_type",
        ),
        CheckConstraint(
            (
                "movement_type NOT IN ('sale', 'cancellation_return') OR (order_id IS "
                "NOT NULL AND order_item_id IS NOT NULL)"
            ),
            name="sale_and_return_require_order_item",
        ),
        ForeignKeyConstraint(
            ["batch_id", "variant_id"],
            ["inventory_batches.id", "inventory_batches.variant_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["order_item_id", "variant_id"],
            ["order_items.id", "order_items.variant_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["order_item_id", "order_id"],
            ["order_items.id", "order_items.order_id"],
            ondelete="RESTRICT",
        ),
        Index("idx_inventory_movements_variant_created", "variant_id", text("created_at DESC")),
        Index("idx_inventory_movements_batch_created", "batch_id", text("created_at DESC")),
        Index(
            "idx_inventory_movements_order",
            "order_id",
            postgresql_where=text("order_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    variant_id: Mapped[int] = mapped_column(
        ForeignKey("product_variants.id", ondelete="RESTRICT"), nullable=False
    )
    batch_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    movement_type: Mapped[str] = mapped_column(String(30), nullable=False)
    quantity_delta: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    quantity_after: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500))
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id", ondelete="SET NULL"))
    order_item_id: Mapped[int | None] = mapped_column(
        ForeignKey("order_items.id", ondelete="SET NULL")
    )
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class OrderItemBatch(Base):
    __tablename__ = "order_item_batches"
    __table_args__ = (
        CheckConstraint("allocated_quantity > 0", name="allocated_quantity_positive"),
        UniqueConstraint("order_item_id", "batch_id", name="uq_order_item_batches_item_batch"),
        ForeignKeyConstraint(
            ["order_item_id", "variant_id"],
            ["order_items.id", "order_items.variant_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["batch_id", "variant_id"],
            ["inventory_batches.id", "inventory_batches.variant_id"],
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    order_item_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    batch_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    variant_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    allocated_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)


class InventoryReservation(Base):
    __tablename__ = "inventory_reservations"
    __table_args__ = (
        CheckConstraint("reserved_quantity > 0", name="reserved_quantity_positive"),
        CheckConstraint(
            "status IN ('reserved', 'consumed', 'released', 'expired')", name="status_allowed"
        ),
        CheckConstraint(
            (
                "(status = 'reserved' AND closed_at IS NULL) OR (status <> 'reserved' "
                "AND closed_at IS NOT NULL)"
            ),
            name="closed_at_matches_status",
        ),
        ForeignKeyConstraint(
            ["order_item_id", "variant_id"],
            ["order_items.id", "order_items.variant_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["batch_id", "variant_id"],
            ["inventory_batches.id", "inventory_batches.variant_id"],
            ondelete="RESTRICT",
        ),
        Index(
            "uq_inventory_reservations_active_item_batch",
            "order_item_id",
            "batch_id",
            unique=True,
            postgresql_where=text("status = 'reserved'"),
        ),
        Index("idx_inventory_reservations_batch_status_expiry", "batch_id", "status", "expires_at"),
        Index("idx_inventory_reservations_order_item", "order_item_id", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    order_item_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    batch_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    variant_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reserved_quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    status: Mapped[str] = mapped_column(
        String(15), nullable=False, server_default=text("'reserved'")
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class InventoryOperationRequest(Base):
    """Durable once-only inventory-write receipt, scoped to actor and operation.

    Written with stock and ledger rows in the *same* database transaction.
    A replay cannot silently change a prior receipt or mutate inventory again.
    """

    __tablename__ = "inventory_operation_requests"
    __table_args__ = (
        UniqueConstraint(
            "actor_user_id",
            "operation_type",
            "idempotency_key",
            name="uq_inventory_operation_actor_type_key",
        ),
        CheckConstraint("LENGTH(request_hash) = 64", name="request_hash_length"),
        CheckConstraint("LENGTH(idempotency_key) BETWEEN 8 AND 128", name="idempotency_key_length"),
        Index("idx_inventory_operation_created", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    actor_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    operation_type: Mapped[str] = mapped_column(String(40), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    batch_id: Mapped[int] = mapped_column(
        ForeignKey("inventory_batches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    movement_id: Mapped[int] = mapped_column(
        ForeignKey("inventory_movements.id", ondelete="RESTRICT"),
        nullable=False,
    )
    response_data: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )
