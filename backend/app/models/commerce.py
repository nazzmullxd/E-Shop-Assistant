"""Cart, coupon, order and payment ORM mappings."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Date, DateTime

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.catalog import ProductVariant
    from app.models.identity import User


class Cart(Base):
    __tablename__ = "carts"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'converted', 'abandoned')", name="status_allowed"),
        Index(
            "uq_carts_one_active_per_user",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'active'"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    user: Mapped[User] = relationship(back_populates="carts")
    items: Mapped[list[CartItem]] = relationship(
        back_populates="cart", cascade="all, delete-orphan"
    )


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        UniqueConstraint("cart_id", "variant_id", name="uq_cart_items_cart_variant"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    cart_id: Mapped[int] = mapped_column(ForeignKey("carts.id", ondelete="CASCADE"), nullable=False)
    variant_id: Mapped[int] = mapped_column(
        ForeignKey("product_variants.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    cart: Mapped[Cart] = relationship(back_populates="items")
    variant: Mapped[ProductVariant] = relationship()


class Coupon(Base):
    __tablename__ = "coupons"
    __table_args__ = (
        CheckConstraint("discount_type IN ('fixed', 'percentage')", name="discount_type_allowed"),
        CheckConstraint("discount_value > 0", name="discount_value_positive"),
        CheckConstraint("minimum_order_amount >= 0", name="minimum_order_nonnegative"),
        CheckConstraint("usage_limit IS NULL OR usage_limit > 0", name="usage_limit_positive"),
        CheckConstraint(
            "per_user_limit IS NULL OR per_user_limit > 0", name="per_user_limit_positive"
        ),
        CheckConstraint("used_count >= 0", name="used_count_nonnegative"),
        CheckConstraint(
            "discount_type <> 'percentage' OR discount_value <= 100", name="percentage_max_100"
        ),
        CheckConstraint(
            "ends_at IS NULL OR starts_at IS NULL OR ends_at >= starts_at", name="valid_date_window"
        ),
        CheckConstraint("BTRIM(code) <> ''", name="code_nonblank"),
        Index("idx_coupons_active_window", "is_active", "starts_at", "ends_at"),
        Index("uq_coupons_code_normalized", text("LOWER(BTRIM(code))"), unique=True),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    code: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(String(255))
    discount_type: Mapped[str] = mapped_column(String(20), nullable=False)
    discount_value: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    minimum_order_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    usage_limit: Mapped[int | None] = mapped_column(Integer)
    per_user_limit: Mapped[int | None] = mapped_column(Integer)
    used_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint(
            (
                "status IN ('pending', 'confirmed', 'processing', 'packed', "
                "'out_for_delivery', 'delivered', 'cancelled', 'failed_delivery')"
            ),
            name="status_allowed",
        ),
        CheckConstraint(
            (
                "payment_status IN ('unpaid', 'pending', 'pending_review', 'paid', "
                "'partially_paid', 'failed', 'cancelled', 'refund_pending', "
                "'partially_refunded', 'refunded')"
            ),
            name="payment_status_allowed",
        ),
        CheckConstraint("subtotal_amount >= 0", name="subtotal_nonnegative"),
        CheckConstraint("discount_amount >= 0", name="discount_nonnegative"),
        CheckConstraint("delivery_fee >= 0", name="delivery_fee_nonnegative"),
        CheckConstraint("total_amount >= 0", name="total_nonnegative"),
        CheckConstraint("paid_amount >= 0", name="paid_amount_nonnegative"),
        CheckConstraint("discount_amount <= subtotal_amount", name="discount_within_subtotal"),
        CheckConstraint(
            "total_amount = subtotal_amount - discount_amount + delivery_fee",
            name="total_matches_components",
        ),
        CheckConstraint("paid_amount <= total_amount", name="paid_within_total"),
        CheckConstraint(
            (
                "(legacy_source IS NULL AND legacy_id IS NULL) OR (legacy_source IS NOT "
                "NULL AND legacy_id IS NOT NULL)"
            ),
            name="legacy_reference_pair",
        ),
        Index(
            "uq_orders_legacy_reference",
            "legacy_source",
            "legacy_id",
            unique=True,
            postgresql_where=text("legacy_source IS NOT NULL AND legacy_id IS NOT NULL"),
        ),
        Index("idx_orders_customer_created", "customer_id", text("created_at DESC")),
        Index("idx_orders_status_created", "status", text("created_at DESC")),
        Index("idx_orders_payment_status_created", "payment_status", text("created_at DESC")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    order_number: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    address_id: Mapped[int | None] = mapped_column(
        ForeignKey("customer_addresses.id", ondelete="SET NULL")
    )
    delivery_zone_id: Mapped[int | None] = mapped_column(
        ForeignKey("delivery_zones.id", ondelete="SET NULL")
    )
    delivery_slot_id: Mapped[int | None] = mapped_column(
        ForeignKey("delivery_slots.id", ondelete="SET NULL")
    )
    coupon_id: Mapped[int | None] = mapped_column(ForeignKey("coupons.id", ondelete="SET NULL"))
    coupon_code_snapshot: Mapped[str | None] = mapped_column(String(60))
    recipient_name_snapshot: Mapped[str] = mapped_column(String(150), nullable=False)
    recipient_phone_snapshot: Mapped[str] = mapped_column(String(30), nullable=False)
    address_line1_snapshot: Mapped[str] = mapped_column(String(255), nullable=False)
    address_line2_snapshot: Mapped[str | None] = mapped_column(String(255))
    area_snapshot: Mapped[str | None] = mapped_column(String(120))
    city_snapshot: Mapped[str] = mapped_column(String(100), nullable=False)
    postal_code_snapshot: Mapped[str | None] = mapped_column(String(20))
    delivery_date: Mapped[date | None] = mapped_column(Date)
    delivery_instructions: Mapped[str | None] = mapped_column(Text)
    subtotal_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )
    delivery_fee: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False, server_default=text("'BDT'"))
    status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default=text("'pending'")
    )
    payment_method: Mapped[str | None] = mapped_column(String(40))
    payment_status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default=text("'unpaid'")
    )
    paid_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )
    customer_note: Mapped[str | None] = mapped_column(Text)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stock_restored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    legacy_source: Mapped[str | None] = mapped_column(String(40))
    legacy_id: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    customer: Mapped[User] = relationship(back_populates="orders", foreign_keys=[customer_id])
    items: Mapped[list[OrderItem]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )
    payment_transactions: Mapped[list[PaymentTransaction]] = relationship(back_populates="order")
    status_history: Mapped[list[OrderStatusHistory]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price >= 0", name="unit_price_nonnegative"),
        CheckConstraint("line_total >= 0", name="line_total_nonnegative"),
        CheckConstraint(
            "variant_id IS NULL OR product_id IS NOT NULL", name="variant_requires_product"
        ),
        UniqueConstraint("id", "variant_id", name="uq_order_items_id_variant"),
        UniqueConstraint("id", "order_id", name="uq_order_items_id_order"),
        ForeignKeyConstraint(
            ["variant_id", "product_id"],
            ["product_variants.id", "product_variants.product_id"],
            ondelete="RESTRICT",
        ),
        Index("idx_order_items_order", "order_id"),
        Index("idx_order_items_variant", "variant_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"))
    variant_id: Mapped[int | None] = mapped_column(
        ForeignKey("product_variants.id", ondelete="SET NULL")
    )
    product_name_snapshot: Mapped[str] = mapped_column(String(180), nullable=False)
    variant_name_snapshot: Mapped[str | None] = mapped_column(String(150))
    sku_snapshot: Mapped[str | None] = mapped_column(String(80))
    unit_code_snapshot: Mapped[str] = mapped_column(String(20), nullable=False)
    package_content_snapshot: Mapped[str | None] = mapped_column(String(80))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    order: Mapped[Order] = relationship(back_populates="items")


class PaymentTransaction(Base):
    __tablename__ = "payment_transactions"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint(
            (
                "status IN ('initiated', 'pending', 'validated', 'failed', 'cancelled', "
                "'refunded', 'partially_refunded')"
            ),
            name="status_allowed",
        ),
        Index(
            "uq_payment_gateway_transaction",
            "gateway",
            "transaction_id",
            unique=True,
            postgresql_where=text("transaction_id IS NOT NULL"),
        ),
        Index("idx_payment_transactions_order_created", "order_id", text("created_at DESC")),
        Index("idx_payment_transactions_status", "status", text("created_at DESC")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False
    )
    gateway: Mapped[str] = mapped_column(String(40), nullable=False)
    transaction_id: Mapped[str | None] = mapped_column(String(120))
    idempotency_key: Mapped[str | None] = mapped_column(String(120), unique=True)
    validation_id: Mapped[str | None] = mapped_column(String(120))
    bank_transaction_id: Mapped[str | None] = mapped_column(String(120))
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False, server_default=text("'BDT'"))
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    gateway_metadata: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    sanitized_response: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    order: Mapped[Order] = relationship(back_populates="payment_transactions")


class OrderStatusHistory(Base):
    __tablename__ = "order_status_history"
    __table_args__ = (
        Index("idx_order_status_history_order_created", "order_id", text("created_at DESC")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    old_status: Mapped[str | None] = mapped_column(String(30))
    new_status: Mapped[str] = mapped_column(String(30), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500))
    changed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    order: Mapped[Order] = relationship(back_populates="status_history")


class CouponRedemption(Base):
    __tablename__ = "coupon_redemptions"
    __table_args__ = (
        CheckConstraint("discount_amount >= 0", name="discount_nonnegative"),
        UniqueConstraint(
            "coupon_id",
            "customer_id",
            "order_id",
            name="uq_coupon_redemptions_coupon_customer_order",
        ),
        Index("idx_coupon_redemptions_coupon", "coupon_id", text("redeemed_at DESC")),
        Index("idx_coupon_redemptions_customer", "customer_id", "coupon_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    coupon_id: Mapped[int] = mapped_column(
        ForeignKey("coupons.id", ondelete="RESTRICT"), nullable=False
    )
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, unique=True
    )
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    redeemed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class CheckoutRequest(Base):
    __tablename__ = "checkout_requests"
    __table_args__ = (
        UniqueConstraint(
            "customer_id", "idempotency_key", name="uq_checkout_requests_customer_key"
        ),
        CheckConstraint("LENGTH(idempotency_key) BETWEEN 8 AND 128", name="idempotency_key_length"),
        CheckConstraint("LENGTH(request_hash) = 64", name="request_hash_length"),
        Index("idx_checkout_requests_created", "created_at"),
    )
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, unique=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
