"""Import all SQLAlchemy models so declarative metadata is complete.

Alembic imports this package before reading ``Base.metadata``. Keep every
persistent table model exported here; view mappings live in ``views.py`` and
use separate metadata so they are not treated as migratable tables.
"""

from app.models.ai import (
    AIApproval,
    AIConversation,
    AIConversationMessage,
    AIRun,
    AIRunStep,
    AISuggestion,
    CustomerAIUsage,
    KnowledgeArticle,
)
from app.models.audit import AuditLog, StoreSetting
from app.models.catalog import Category, Product, ProductImage, ProductVariant
from app.models.commerce import (
    Cart,
    CartItem,
    CheckoutRequest,
    Coupon,
    CouponRedemption,
    Order,
    OrderItem,
    OrderStatusHistory,
    PaymentTransaction,
)
from app.models.delivery import (
    CustomerAddress,
    DeliverySlot,
    DeliveryZone,
    DeliveryZoneCoverage,
    DeliveryZoneSlot,
)
from app.models.email_outbox import EmailOutboxMessage
from app.models.identity import (
    AuthRateLimitBucket,
    CustomerEmailChangeRequest,
    EmailVerificationToken,
    PasswordResetToken,
    StaffInvitation,
    User,
    UserSession,
    UserSessionRefreshToken,
)
from app.models.inventory import (
    InventoryBatch,
    InventoryMovement,
    InventoryOperationRequest,
    InventoryReservation,
    OrderItemBatch,
)
from app.models.support import SupportTicket, TicketAttachment, TicketEvent, TicketMessage
from app.models.views import VariantInventoryAvailability

__all__ = [
    "AIApproval",
    "AIConversation",
    "AIConversationMessage",
    "CustomerAIUsage",
    "AIRun",
    "AIRunStep",
    "AISuggestion",
    "AuditLog",
    "AuthRateLimitBucket",
    "Cart",
    "CartItem",
    "CheckoutRequest",
    "Category",
    "Coupon",
    "CouponRedemption",
    "CustomerAddress",
    "DeliverySlot",
    "DeliveryZone",
    "DeliveryZoneSlot",
    "DeliveryZoneCoverage",
    "EmailOutboxMessage",
    "EmailVerificationToken",
    "CustomerEmailChangeRequest",
    "InventoryBatch",
    "InventoryMovement",
    "InventoryReservation",
    "InventoryOperationRequest",
    "KnowledgeArticle",
    "Order",
    "OrderItem",
    "OrderItemBatch",
    "OrderStatusHistory",
    "PasswordResetToken",
    "PaymentTransaction",
    "Product",
    "ProductImage",
    "ProductVariant",
    "StaffInvitation",
    "StoreSetting",
    "SupportTicket",
    "TicketAttachment",
    "TicketEvent",
    "TicketMessage",
    "User",
    "UserSession",
    "UserSessionRefreshToken",
    "VariantInventoryAvailability",
]
