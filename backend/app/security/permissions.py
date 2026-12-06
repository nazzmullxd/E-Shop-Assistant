"""Central role-to-permission policy for the first eShop Assistant release.

The user table stores one primary role. Permissions are intentionally defined in
code for this MVP; adding a database-managed multi-role permission editor is out
of scope until the product needs multiple simultaneous roles per user.
"""

from __future__ import annotations

from enum import StrEnum
from types import MappingProxyType
from typing import Final

from app.services.errors import PermissionDeniedError


class Permission(StrEnum):
    """Stable permission identifiers used by API dependencies and services."""

    # Customer-owned capabilities. These never imply access to another user's data.
    CUSTOMER_PROFILE_READ_OWN = "customer.profile.read_own"
    CUSTOMER_PROFILE_UPDATE_OWN = "customer.profile.update_own"
    CUSTOMER_EMAIL_CHANGE_OWN = "customer.email_change.own"
    CUSTOMER_ADDRESSES_MANAGE_OWN = "customer.addresses.manage_own"
    CUSTOMER_CART_MANAGE_OWN = "customer.cart.manage_own"
    CUSTOMER_ORDERS_READ_OWN = "customer.orders.read_own"
    CUSTOMER_ORDERS_CANCEL_OWN = "customer.orders.cancel_own"
    CUSTOMER_ASSISTANT_USE = "customer.assistant.use"
    CUSTOMER_SUPPORT_CREATE = "customer.support.create"
    CUSTOMER_SUPPORT_READ_OWN = "customer.support.read_own"
    CUSTOMER_SUPPORT_REPLY_OWN = "customer.support.reply_own"

    # Shared internal catalog visibility.
    CATALOG_PRODUCTS_READ = "catalog.products.read"

    # Catalog and inventory operations.
    CATALOG_PRODUCTS_MANAGE = "catalog.products.manage"
    CATALOG_PRODUCTS_AVAILABILITY_MANAGE = "catalog.products.availability.manage"
    CATALOG_VARIANTS_MANAGE = "catalog.variants.manage"
    CATALOG_CATEGORIES_MANAGE = "catalog.categories.manage"
    INVENTORY_READ = "inventory.read"
    INVENTORY_ADJUST = "inventory.adjust"
    INVENTORY_BATCHES_MANAGE = "inventory.batches.manage"
    INVENTORY_LEDGER_READ = "inventory.ledger.read"

    # Commerce and finance.
    ORDERS_READ = "orders.read"
    ORDERS_READ_FOR_SUPPORT = "orders.read_for_support"
    ORDERS_FULFILL = "orders.fulfill"
    ORDERS_CANCEL = "orders.cancel"
    PAYMENTS_READ = "payments.read"
    COUPONS_MANAGE = "coupons.manage"
    DELIVERY_MANAGE = "delivery.manage"

    # Customers and support operations.
    CUSTOMERS_READ = "customers.read"
    CUSTOMERS_READ_FOR_SUPPORT = "customers.read_for_support"
    SUPPORT_TICKETS_READ = "support.tickets.read"
    SUPPORT_TICKETS_UPDATE = "support.tickets.update"
    SUPPORT_TICKETS_ASSIGN = "support.tickets.assign"
    SUPPORT_TICKETS_REPLY = "support.tickets.reply"
    SUPPORT_TICKETS_INTERNAL_NOTE = "support.tickets.internal_note"

    # Reporting and AI operations.
    ANALYTICS_SALES_READ = "analytics.sales.read"
    ANALYTICS_ORDERS_READ = "analytics.orders.read"
    ANALYTICS_INVENTORY_READ = "analytics.inventory.read"
    ANALYTICS_SUPPORT_READ = "analytics.support.read"
    SUPPORT_ASSISTANT_USE = "assistant.support.use"
    MANAGER_ASSISTANT_USE = "assistant.manager.use"
    AI_ACTIVITY_READ = "ai_activity.read"
    KNOWLEDGE_BASE_READ = "knowledge_base.read"
    KNOWLEDGE_BASE_MANAGE = "knowledge_base.manage"
    AUDIT_LOGS_READ = "audit_logs.read"
    AUTH_AUDIT_READ = "auth_audit.read"

    # Super-admin-only administration.
    TEAM_MANAGE = "team.manage"
    STORE_SETTINGS_MANAGE = "store_settings.manage"

    # Explicitly scoped exports; possessing one does not grant all exports.
    EXPORT_PRODUCTS = "exports.products"
    EXPORT_ORDERS = "exports.orders"
    EXPORT_CUSTOMERS = "exports.customers"
    EXPORT_INVENTORY = "exports.inventory"
    EXPORT_SUPPORT = "exports.support"




CUSTOMER_PERMISSIONS: Final[frozenset[Permission]] = frozenset(
    {
        Permission.CUSTOMER_PROFILE_READ_OWN,
        Permission.CUSTOMER_PROFILE_UPDATE_OWN,
        Permission.CUSTOMER_EMAIL_CHANGE_OWN,
        Permission.CUSTOMER_ADDRESSES_MANAGE_OWN,
        Permission.CUSTOMER_CART_MANAGE_OWN,
        Permission.CUSTOMER_ORDERS_READ_OWN,
        Permission.CUSTOMER_ORDERS_CANCEL_OWN,
        Permission.CUSTOMER_ASSISTANT_USE,
        Permission.CUSTOMER_SUPPORT_CREATE,
        Permission.CUSTOMER_SUPPORT_READ_OWN,
        Permission.CUSTOMER_SUPPORT_REPLY_OWN,
    }
)

SUPPORT_PERMISSIONS: Final[frozenset[Permission]] = frozenset(
    {
        Permission.CATALOG_PRODUCTS_READ,
        Permission.CUSTOMERS_READ_FOR_SUPPORT,
        Permission.ORDERS_READ_FOR_SUPPORT,
        Permission.SUPPORT_TICKETS_READ,
        Permission.SUPPORT_TICKETS_UPDATE,
        Permission.SUPPORT_TICKETS_ASSIGN,
        Permission.SUPPORT_TICKETS_REPLY,
        Permission.SUPPORT_TICKETS_INTERNAL_NOTE,
        Permission.ANALYTICS_SUPPORT_READ,
        Permission.SUPPORT_ASSISTANT_USE,
        Permission.KNOWLEDGE_BASE_READ,
        Permission.EXPORT_SUPPORT,
    }
)

INVENTORY_PERMISSIONS: Final[frozenset[Permission]] = frozenset(
    {
        Permission.CATALOG_PRODUCTS_READ,
        Permission.CATALOG_PRODUCTS_AVAILABILITY_MANAGE,
        Permission.CATALOG_VARIANTS_MANAGE,
        Permission.CATALOG_CATEGORIES_MANAGE,
        Permission.INVENTORY_READ,
        Permission.INVENTORY_ADJUST,
        Permission.INVENTORY_BATCHES_MANAGE,
        Permission.INVENTORY_LEDGER_READ,
        Permission.ANALYTICS_INVENTORY_READ,
        Permission.EXPORT_PRODUCTS,
        Permission.EXPORT_INVENTORY,
    }
)

MANAGER_PERMISSIONS: Final[frozenset[Permission]] = frozenset(
    {
        Permission.CATALOG_PRODUCTS_READ,
        Permission.CATALOG_PRODUCTS_MANAGE,
        Permission.CATALOG_PRODUCTS_AVAILABILITY_MANAGE,
        Permission.CATALOG_VARIANTS_MANAGE,
        Permission.CATALOG_CATEGORIES_MANAGE,
        Permission.INVENTORY_READ,
        Permission.INVENTORY_ADJUST,
        Permission.INVENTORY_BATCHES_MANAGE,
        Permission.INVENTORY_LEDGER_READ,
        Permission.ORDERS_READ,
        Permission.ORDERS_FULFILL,
        Permission.ORDERS_CANCEL,
        Permission.PAYMENTS_READ,
        Permission.COUPONS_MANAGE,
        Permission.DELIVERY_MANAGE,
        Permission.CUSTOMERS_READ,
        Permission.CUSTOMERS_READ_FOR_SUPPORT,
        Permission.ORDERS_READ_FOR_SUPPORT,
        Permission.SUPPORT_TICKETS_READ,
        Permission.SUPPORT_TICKETS_UPDATE,
        Permission.SUPPORT_TICKETS_ASSIGN,
        Permission.SUPPORT_TICKETS_REPLY,
        Permission.SUPPORT_TICKETS_INTERNAL_NOTE,
        Permission.ANALYTICS_SALES_READ,
        Permission.ANALYTICS_ORDERS_READ,
        Permission.ANALYTICS_INVENTORY_READ,
        Permission.ANALYTICS_SUPPORT_READ,
        Permission.SUPPORT_ASSISTANT_USE,
        Permission.MANAGER_ASSISTANT_USE,
        Permission.AI_ACTIVITY_READ,
        Permission.KNOWLEDGE_BASE_READ,
        Permission.KNOWLEDGE_BASE_MANAGE,
        Permission.AUDIT_LOGS_READ,
        Permission.EXPORT_PRODUCTS,
        Permission.EXPORT_ORDERS,
        Permission.EXPORT_CUSTOMERS,
        Permission.EXPORT_INVENTORY,
        Permission.EXPORT_SUPPORT,
    }
)

SUPER_ADMIN_PERMISSIONS: Final[frozenset[Permission]] = frozenset(
    set(MANAGER_PERMISSIONS)
    | {
        Permission.TEAM_MANAGE,
        Permission.STORE_SETTINGS_MANAGE,
        Permission.AUTH_AUDIT_READ,
    }
)

ROLE_PERMISSIONS: Final = MappingProxyType(
    {
        "customer": CUSTOMER_PERMISSIONS,
        "support": SUPPORT_PERMISSIONS,
        "inventory": INVENTORY_PERMISSIONS,
        "manager": MANAGER_PERMISSIONS,
        "super_admin": SUPER_ADMIN_PERMISSIONS,
    }
)


def permissions_for_role(role: str) -> frozenset[Permission]:
    """Return the explicit permission set; unknown roles fail closed."""
    return ROLE_PERMISSIONS.get(role, frozenset())


def role_has_permission(role: str, permission: Permission | str) -> bool:
    """Check a single permission without granting access for unknown roles."""
    try:
        normalized = permission if isinstance(permission, Permission) else Permission(permission)
    except ValueError:
        return False
    return normalized in permissions_for_role(role)


def ensure_role_has_permissions(role: str, *permissions: Permission | str) -> None:
    """Enforce permissions inside a service as well as at the HTTP boundary."""
    if not permissions:
        raise ValueError("At least one permission is required.")
    if not all(role_has_permission(role, permission) for permission in permissions):
        raise PermissionDeniedError()


def ensure_role_has_any_permission(role: str, *permissions: Permission | str) -> None:
    """Enforce an any-of permission rule inside an application service."""
    if not permissions:
        raise ValueError("At least one permission is required.")
    if not any(role_has_permission(role, permission) for permission in permissions):
        raise PermissionDeniedError()


def ensure_resource_owner(
    *,
    actor_id: int,
    resource_owner_id: int,
    role: str,
    own_permission: Permission | str,
) -> None:
    """Enforce customer-owned resource access in a service/use case.

    Staff access to customer resources must use a separate permission check and
    a repository query constrained to the assigned/authorized business context;
    this helper intentionally grants no staff-wide bypass.
    """
    if actor_id != resource_owner_id or not role_has_permission(role, own_permission):
        raise PermissionDeniedError()
