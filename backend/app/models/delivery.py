"""Customer address and delivery-zone/slot ORM mappings."""

from __future__ import annotations

from datetime import datetime, time
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import DateTime, Time

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.identity import User


class CustomerAddress(Base):
    __tablename__ = "customer_addresses"
    __table_args__ = (
        Index("idx_customer_addresses_user", "user_id"),
        Index(
            "uq_customer_addresses_one_default",
            "user_id",
            unique=True,
            postgresql_where=text("is_default = TRUE"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    label: Mapped[str | None] = mapped_column(String(60))
    recipient_name: Mapped[str] = mapped_column(String(150), nullable=False)
    phone: Mapped[str] = mapped_column(String(30), nullable=False)
    address_line1: Mapped[str] = mapped_column(String(255), nullable=False)
    address_line2: Mapped[str | None] = mapped_column(String(255))
    area: Mapped[str | None] = mapped_column(String(120))
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    postal_code: Mapped[str | None] = mapped_column(String(20))
    delivery_instructions: Mapped[str | None] = mapped_column(Text)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    user: Mapped[User] = relationship(back_populates="addresses")


class DeliveryZone(Base):
    __tablename__ = "delivery_zones"
    __table_args__ = (
        CheckConstraint("delivery_fee >= 0", name="delivery_fee_nonnegative"),
        CheckConstraint(
            "free_delivery_threshold IS NULL OR free_delivery_threshold >= 0",
            name="free_delivery_threshold_nonnegative",
        ),
        CheckConstraint("minimum_order_amount >= 0", name="minimum_order_nonnegative"),
        Index("idx_delivery_zones_active", "is_active", "name"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    delivery_fee: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )
    free_delivery_threshold: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    minimum_order_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class DeliveryZoneCoverage(Base):
    """Explicit locality/postal-code coverage rule belonging to one zone.

    Stored keys are canonicalized by configuration tooling, not inferred from
    user-provided addresses. A null area/postal key is a deliberate wildcard.
    """

    __tablename__ = "delivery_zone_coverages"
    __table_args__ = (
        CheckConstraint("LENGTH(TRIM(city_key)) > 0", name="city_required"),
        CheckConstraint("area_key IS NULL OR LENGTH(TRIM(area_key)) > 0", name="area_nonempty"),
        CheckConstraint(
            "postal_code_key IS NULL OR LENGTH(TRIM(postal_code_key)) > 0", name="postal_nonempty"
        ),
        Index("idx_delivery_zone_coverages_city_active", "city_key", "is_active"),
        Index("idx_delivery_zone_coverages_zone", "delivery_zone_id"),
        Index(
            "uq_delivery_zone_coverages_rule",
            "delivery_zone_id",
            "city_key",
            text("COALESCE(area_key, '')"),
            text("COALESCE(postal_code_key, '')"),
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    delivery_zone_id: Mapped[int] = mapped_column(
        ForeignKey("delivery_zones.id", ondelete="CASCADE"), nullable=False
    )
    city_key: Mapped[str] = mapped_column(String(100), nullable=False)
    area_key: Mapped[str | None] = mapped_column(String(120))
    postal_code_key: Mapped[str | None] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    zone: Mapped[DeliveryZone] = relationship()


class DeliverySlot(Base):
    __tablename__ = "delivery_slots"
    __table_args__ = (
        CheckConstraint("max_orders IS NULL OR max_orders > 0", name="max_orders_positive"),
        CheckConstraint("end_time > start_time", name="end_after_start"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    label: Mapped[str] = mapped_column(String(100), nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    max_orders: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class DeliveryZoneSlot(Base):
    __tablename__ = "delivery_zone_slots"

    delivery_zone_id: Mapped[int] = mapped_column(
        ForeignKey("delivery_zones.id", ondelete="CASCADE"), primary_key=True
    )
    delivery_slot_id: Mapped[int] = mapped_column(
        ForeignKey("delivery_slots.id", ondelete="CASCADE"), primary_key=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
