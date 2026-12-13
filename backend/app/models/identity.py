"""Identity, user and persisted-session ORM mappings."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import DateTime

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.commerce import Cart, Order
    from app.models.delivery import CustomerAddress
    from app.models.support import SupportTicket


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('customer', 'support', 'inventory', 'manager', 'super_admin')",
            name="role_allowed",
        ),
        Index(
            "uq_users_email_lower",
            text("LOWER(BTRIM(email))"),
            unique=True,
            postgresql_where=text("email IS NOT NULL AND BTRIM(email) <> ''"),
        ),
        Index(
            "uq_users_username_lower",
            text("LOWER(BTRIM(username))"),
            unique=True,
            postgresql_where=text("username IS NOT NULL AND BTRIM(username) <> ''"),
        ),
        Index("idx_users_role_active", "role", "is_active"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    username: Mapped[str | None] = mapped_column(String(100))
    email: Mapped[str | None] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(30))
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'customer'"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    phone_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    addresses: Mapped[list[CustomerAddress]] = relationship(back_populates="user")
    sessions: Mapped[list[UserSession]] = relationship(back_populates="user")
    password_reset_tokens: Mapped[list[PasswordResetToken]] = relationship(back_populates="user")
    email_verification_tokens: Mapped[list[EmailVerificationToken]] = relationship(
        back_populates="user"
    )
    email_change_requests: Mapped[list[CustomerEmailChangeRequest]] = relationship(
        back_populates="user"
    )
    staff_invitations: Mapped[list[StaffInvitation]] = relationship(back_populates="user")
    carts: Mapped[list[Cart]] = relationship(back_populates="user")
    orders: Mapped[list[Order]] = relationship(
        back_populates="customer", foreign_keys="Order.customer_id"
    )
    support_tickets: Mapped[list[SupportTicket]] = relationship(
        back_populates="customer", foreign_keys="SupportTicket.customer_id"
    )


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"
    __table_args__ = (Index("idx_password_reset_user_created", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    user: Mapped[User] = relationship(back_populates="password_reset_tokens")


class UserSession(Base):
    __tablename__ = "user_sessions"
    __table_args__ = (
        Index(
            "idx_user_sessions_user_active",
            "user_id",
            text("expires_at DESC"),
            postgresql_where=text("revoked_at IS NULL"),
        ),
        Index(
            "idx_user_sessions_expiry",
            "expires_at",
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    refresh_token_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    user_agent: Mapped[str | None] = mapped_column(Text)
    ip_address: Mapped[str | None] = mapped_column(INET)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    user: Mapped[User] = relationship(back_populates="sessions")
    refresh_tokens: Mapped[list[UserSessionRefreshToken]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )


class UserSessionRefreshToken(Base):
    """Append-only refresh-token history used for one-time rotation and replay detection."""

    __tablename__ = "user_session_refresh_tokens"
    __table_args__ = (
        Index("idx_user_session_refresh_tokens_session_created", "session_id", "created_at"),
        Index(
            "idx_user_session_refresh_tokens_consumed",
            "consumed_at",
            postgresql_where=text("consumed_at IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("user_sessions.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    session: Mapped[UserSession] = relationship(back_populates="refresh_tokens")


# Imports at module end keep the model registry import graph simple. Relationships
# use string class names and are resolved after app.models imports every module.


class EmailVerificationToken(Base):
    """One-time email-verification token; only its SHA-256 digest is stored."""

    __tablename__ = "email_verification_tokens"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_email_verification_tokens_token_hash"),
        Index("idx_email_verification_user_created", "user_id", "created_at"),
        Index(
            "idx_email_verification_expiry",
            "expires_at",
            postgresql_where=text("used_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    user: Mapped[User] = relationship(back_populates="email_verification_tokens")


class StaffInvitation(Base):
    """One-time invitation for a newly provisioned staff account."""

    __tablename__ = "staff_invitations"
    __table_args__ = (
        CheckConstraint(
            "NOT (accepted_at IS NOT NULL AND revoked_at IS NOT NULL)",
            name="accepted_or_revoked_not_both",
        ),
        UniqueConstraint("token_hash", name="uq_staff_invitations_token_hash"),
        Index("idx_staff_invitations_user_created", "user_id", "created_at"),
        Index(
            "idx_staff_invitations_expiry",
            "expires_at",
            postgresql_where=text("accepted_at IS NULL AND revoked_at IS NULL"),
        ),
        Index(
            "uq_staff_invitations_pending_user",
            "user_id",
            unique=True,
            postgresql_where=text("accepted_at IS NULL AND revoked_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    user: Mapped[User] = relationship(back_populates="staff_invitations")


class CustomerEmailChangeRequest(Base):
    """One-time request to change a customer's account email address."""

    __tablename__ = "customer_email_change_requests"
    __table_args__ = (
        CheckConstraint(
            "NOT (consumed_at IS NOT NULL AND revoked_at IS NOT NULL)",
            name="consumed_or_revoked_not_both",
        ),
        UniqueConstraint("token_hash", name="uq_customer_email_change_token_hash"),
        Index("idx_customer_email_change_user_created", "user_id", "created_at"),
        Index(
            "idx_customer_email_change_expiry",
            "expires_at",
            postgresql_where=text("consumed_at IS NULL AND revoked_at IS NULL"),
        ),
        Index(
            "uq_customer_email_change_pending_user",
            "user_id",
            unique=True,
            postgresql_where=text("consumed_at IS NULL AND revoked_at IS NULL"),
        ),
        Index(
            "uq_customer_email_change_pending_email",
            text("LOWER(BTRIM(requested_email))"),
            unique=True,
            postgresql_where=text("consumed_at IS NULL AND revoked_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    requested_email: Mapped[str] = mapped_column(String(254), nullable=False)
    token_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    user: Mapped[User] = relationship(back_populates="email_change_requests")


class AuthRateLimitBucket(Base):
    """Fixed-window counters keyed by HMAC digest, never by raw IP/email/token."""

    __tablename__ = "auth_rate_limit_buckets"
    __table_args__ = (
        CheckConstraint("hit_count > 0", name="hit_count_positive"),
        Index("idx_auth_rate_limit_buckets_expiry", "expires_at"),
        Index("idx_auth_rate_limit_buckets_scope_updated", "scope", "updated_at"),
    )

    key_digest: Mapped[str] = mapped_column(CHAR(64), primary_key=True)
    scope: Mapped[str] = mapped_column(String(80), nullable=False)
    hit_count: Mapped[int] = mapped_column(Integer, nullable=False)
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
