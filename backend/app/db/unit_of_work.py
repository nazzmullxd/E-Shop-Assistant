"""Explicit transaction boundary for a group of repository operations."""

from __future__ import annotations

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.repositories.audit import AuditLogRepository
from app.repositories.cart import CartRepository
from app.repositories.catalog import (
    CategoryRepository,
    ProductImageRepository,
    ProductRepository,
    ProductVariantRepository,
)
from app.repositories.customer_assistant import CustomerAssistantRepository
from app.repositories.delivery import (
    CustomerAddressRepository,
    DeliveryZoneCoverageRepository,
    DeliveryZoneRepository,
)
from app.repositories.email_outbox import EmailOutboxRepository
from app.repositories.identity import (
    CustomerEmailChangeRequestRepository,
    EmailVerificationTokenRepository,
    PasswordResetTokenRepository,
    StaffInvitationRepository,
    UserRepository,
    UserSessionRefreshTokenRepository,
    UserSessionRepository,
)
from app.repositories.inventory import InventoryAllocationRepository, InventoryWriteRepository
from app.repositories.knowledge import KnowledgeArticleRepository
from app.repositories.orders import OrderRepository
from app.repositories.support import SupportRepository


class SqlAlchemyUnitOfWork:
    """Expose repositories sharing one session and one transaction.

    The Unit of Work does not own or close the injected Session. FastAPI's
    request-scoped database dependency owns session cleanup. Call ``commit``
    explicitly for a successful write use case; otherwise call ``rollback``.
    """

    def __init__(self, session: Session) -> None:
        self.session = session
        self.products = ProductRepository(session)
        self.product_variants = ProductVariantRepository(session)
        self.product_images = ProductImageRepository(session)
        self.categories = CategoryRepository(session)
        self.customer_addresses = CustomerAddressRepository(session)
        self.delivery_zone_coverages = DeliveryZoneCoverageRepository(session)
        self.delivery_zones = DeliveryZoneRepository(session)
        self.users = UserRepository(session)
        self.email_verification_tokens = EmailVerificationTokenRepository(session)
        self.customer_email_change_requests = CustomerEmailChangeRequestRepository(session)
        self.staff_invitations = StaffInvitationRepository(session)
        self.password_reset_tokens = PasswordResetTokenRepository(session)
        self.user_sessions = UserSessionRepository(session)
        self.session_refresh_tokens = UserSessionRefreshTokenRepository(session)
        self.orders = OrderRepository(session)
        self.carts = CartRepository(session)
        self.inventory_writes = InventoryWriteRepository(session)
        self.inventory_allocations = InventoryAllocationRepository(session)
        self.audit_logs = AuditLogRepository(session)
        self.email_outbox = EmailOutboxRepository(session)
        self.knowledge_articles = KnowledgeArticleRepository(session)
        self.customer_assistant = CustomerAssistantRepository(session)
        self.support = SupportRepository(session)
        self._committed = False

    @property
    def committed(self) -> bool:
        return self._committed

    def commit(self) -> None:
        """Commit all staged changes, rolling back if the database rejects them."""
        try:
            self.session.commit()
            self._committed = True
        except SQLAlchemyError:
            self.session.rollback()
            self._committed = False
            raise

    def rollback(self) -> None:
        self.session.rollback()
        self._committed = False

    def flush(self) -> None:
        """Send pending statements to PostgreSQL without ending the transaction."""
        self.session.flush()

    def __enter__(self) -> SqlAlchemyUnitOfWork:
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> bool:  # type: ignore[no-untyped-def]
        if exc_type is not None or not self._committed:
            self.rollback()
        return False
