from __future__ import annotations

import pytest

from app.security.permissions import (
    Permission,
    ensure_role_has_any_permission,
    ensure_role_has_permissions,
    ensure_resource_owner,
    permissions_for_role,
    role_has_permission,
)
from app.services.errors import PermissionDeniedError


def test_customer_receives_only_customer_owned_permissions() -> None:
    permissions = permissions_for_role("customer")
    assert Permission.CUSTOMER_ORDERS_READ_OWN in permissions
    assert Permission.CUSTOMER_ADDRESSES_MANAGE_OWN in permissions
    assert Permission.CATALOG_PRODUCTS_MANAGE not in permissions
    assert Permission.ORDERS_READ not in permissions
    assert Permission.PAYMENTS_READ not in permissions
    assert Permission.TEAM_MANAGE not in permissions


def test_support_can_work_tickets_without_inventory_or_financial_access() -> None:
    permissions = permissions_for_role("support")
    assert Permission.SUPPORT_TICKETS_READ in permissions
    assert Permission.SUPPORT_TICKETS_REPLY in permissions
    assert Permission.SUPPORT_ASSISTANT_USE in permissions
    assert Permission.CUSTOMERS_READ_FOR_SUPPORT in permissions
    assert Permission.CATALOG_PRODUCTS_READ in permissions
    assert Permission.INVENTORY_ADJUST not in permissions
    assert Permission.PAYMENTS_READ not in permissions
    assert Permission.ORDERS_READ not in permissions
    assert Permission.TEAM_MANAGE not in permissions


def test_inventory_can_manage_catalog_and_stock_but_not_orders_or_finance() -> None:
    permissions = permissions_for_role("inventory")
    assert Permission.CATALOG_PRODUCTS_AVAILABILITY_MANAGE in permissions
    assert Permission.CATALOG_VARIANTS_MANAGE in permissions
    assert Permission.CATALOG_CATEGORIES_MANAGE in permissions
    assert Permission.CATALOG_PRODUCTS_MANAGE not in permissions
    assert Permission.INVENTORY_ADJUST in permissions
    assert Permission.INVENTORY_BATCHES_MANAGE in permissions
    assert Permission.INVENTORY_LEDGER_READ in permissions
    assert Permission.ORDERS_READ not in permissions
    assert Permission.ORDERS_READ_FOR_SUPPORT not in permissions
    assert Permission.PAYMENTS_READ not in permissions
    assert Permission.TEAM_MANAGE not in permissions


def test_support_linked_context_permissions_are_scoped_and_distinct() -> None:
    support = permissions_for_role("support")
    manager = permissions_for_role("manager")
    assert Permission.ORDERS_READ_FOR_SUPPORT in support
    assert Permission.CUSTOMERS_READ_FOR_SUPPORT in support
    assert Permission.ORDERS_READ not in support
    assert Permission.CUSTOMERS_READ not in support
    assert Permission.ORDERS_READ in manager
    assert Permission.CUSTOMERS_READ in manager


def test_manager_has_operational_access_but_not_sensitive_global_administration() -> None:
    permissions = permissions_for_role("manager")
    assert Permission.ORDERS_READ in permissions
    assert Permission.ORDERS_FULFILL in permissions
    assert Permission.PAYMENTS_READ in permissions
    assert Permission.DELIVERY_MANAGE in permissions
    assert Permission.COUPONS_MANAGE in permissions
    assert Permission.MANAGER_ASSISTANT_USE in permissions
    assert Permission.AUDIT_LOGS_READ in permissions
    assert Permission.TEAM_MANAGE not in permissions
    assert Permission.STORE_SETTINGS_MANAGE not in permissions


def test_super_admin_inherits_manager_permissions_and_sensitive_administration() -> None:
    manager = permissions_for_role("manager")
    super_admin = permissions_for_role("super_admin")
    assert manager.issubset(super_admin)
    assert Permission.TEAM_MANAGE in super_admin
    assert Permission.STORE_SETTINGS_MANAGE in super_admin


def test_unknown_role_fails_closed() -> None:
    assert permissions_for_role("unknown") == frozenset()
    assert role_has_permission("unknown", Permission.ORDERS_READ) is False


def test_unknown_permission_fails_closed() -> None:
    assert role_has_permission("super_admin", "made_up.permission") is False


def test_service_permission_guard_requires_all_permissions() -> None:
    ensure_role_has_permissions("manager", Permission.ORDERS_READ, Permission.PAYMENTS_READ)
    with pytest.raises(PermissionDeniedError):
        ensure_role_has_permissions("inventory", Permission.INVENTORY_ADJUST, Permission.PAYMENTS_READ)


def test_service_permission_guard_supports_any_permission() -> None:
    ensure_role_has_any_permission("support", Permission.SUPPORT_TICKETS_READ, Permission.INVENTORY_ADJUST)
    with pytest.raises(PermissionDeniedError):
        ensure_role_has_any_permission("customer", Permission.PAYMENTS_READ, Permission.INVENTORY_ADJUST)


def test_permission_guards_reject_empty_policy() -> None:
    with pytest.raises(ValueError):
        ensure_role_has_permissions("manager")
    with pytest.raises(ValueError):
        ensure_role_has_any_permission("manager")


def test_customer_can_access_owned_resource_with_matching_own_permission() -> None:
    ensure_resource_owner(
        actor_id=15,
        resource_owner_id=15,
        role="customer",
        own_permission=Permission.CUSTOMER_ORDERS_READ_OWN,
    )


def test_customer_cannot_access_another_customers_resource() -> None:
    with pytest.raises(PermissionDeniedError):
        ensure_resource_owner(
            actor_id=15,
            resource_owner_id=16,
            role="customer",
            own_permission=Permission.CUSTOMER_ORDERS_READ_OWN,
        )


def test_staff_role_cannot_use_customer_ownership_bypass() -> None:
    with pytest.raises(PermissionDeniedError):
        ensure_resource_owner(
            actor_id=15,
            resource_owner_id=15,
            role="support",
            own_permission=Permission.CUSTOMER_ORDERS_READ_OWN,
        )


def test_authentication_audit_read_is_super_admin_only() -> None:
    assert Permission.AUTH_AUDIT_READ in permissions_for_role("super_admin")
    assert Permission.AUTH_AUDIT_READ not in permissions_for_role("manager")
    assert Permission.AUTH_AUDIT_READ not in permissions_for_role("support")
    assert Permission.AUTH_AUDIT_READ not in permissions_for_role("customer")
