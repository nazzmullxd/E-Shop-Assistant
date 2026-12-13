"""Phase 10 Part 1 planned contract/security assertions (no live endpoints)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError
from sqlalchemy import CheckConstraint, Index, UniqueConstraint

from app.main import create_app
from app.models.catalog import ProductVariant
from app.models.commerce import Cart, CartItem, Coupon, CouponRedemption
from app.schemas.cart import (
    CartItemRead,
    CartItemUpsertRequest,
    CartRead,
)
from app.security.permissions import Permission, role_has_permission


def test_source_has_one_active_cart_per_user_and_unique_cart_lines():
    indexes = [a for a in Cart.__table__.indexes if isinstance(a, Index)]
    assert any(i.name == "uq_carts_one_active_per_user" and i.unique for i in indexes)
    uniques = [a for a in CartItem.__table__.constraints if isinstance(a, UniqueConstraint)]
    assert any({c.name for c in u.columns} == {"cart_id", "variant_id"} for u in uniques)
    assert CartItem.__table__.c.quantity.type.scale == 3
    assert CartItem.__table__.c.quantity.type.precision == 12


def test_coupon_schema_records_redemption_and_limits():
    assert {
        "usage_limit",
        "per_user_limit",
        "used_count",
        "starts_at",
        "ends_at",
        "is_active",
    } <= set(Coupon.__table__.columns.keys())
    assert "order_id" in CouponRedemption.__table__.columns.keys()
    assert CouponRedemption.__table__.c.order_id.unique
    assert any(i.name == "uq_coupons_code_normalized" for i in Coupon.__table__.indexes)
    assert any(
        isinstance(c, CheckConstraint) and c.name.endswith("percentage_max_100")
        for c in Coupon.__table__.constraints
    )


@pytest.mark.parametrize("value", ["1", "0.125", 2, Decimal("3.000"), "999999999.999"])
def test_upsert_accepts_exact_positive_quantities(value):
    req = CartItemUpsertRequest(quantity=value)
    assert req.quantity > 0
    assert req.quantity.as_tuple().exponent >= -3


@pytest.mark.parametrize(
    "value", ["0", "-1", "1.0001", "9999999999", "NaN", "Infinity", 0.2, True, None]
)
def test_upsert_rejects_invalid_or_imprecise_quantities(value):
    with pytest.raises(ValidationError):
        CartItemUpsertRequest(quantity=value)


@pytest.mark.parametrize(
    "body",
    [
        {"quantity": "1", "customer_id": 77},
        {"quantity": "1", "cart_id": 66},
        {"quantity": "1", "variant_id": 99},
        {"quantity": "1", "unit_price": "0.01"},
        {"quantity": "1", "subtotal_amount": "0.00"},
    ],
)
def test_cart_write_contract_rejects_foreign_identity_and_browser_prices(body):
    with pytest.raises(ValidationError):
        CartItemUpsertRequest(**body)


def test_empty_cart_response_has_safe_ephemeral_projection():
    now = datetime.now(UTC)
    result = CartRead(cart_id=None, items=[], priced_at=now)
    assert result.status == "active" and result.currency == "BDT"
    assert result.subtotal_amount == 0 and not result.can_checkout
    with pytest.raises(ValidationError):
        CartRead(cart_id=None, items=[], can_checkout=True, priced_at=now)
    with pytest.raises(ValidationError):
        CartRead(cart_id=None, items=[], priced_at=now.replace(tzinfo=None))


@pytest.mark.parametrize(
    "role,customer,staff",
    [
        ("customer", True, False),
        ("support", False, False),
        ("inventory", False, False),
        ("manager", False, True),
        ("super_admin", False, True),
        ("unknown", False, False),
    ],
)
def test_existing_permissions_enforce_customer_and_staff_boundary(role, customer, staff):
    assert role_has_permission(role, Permission.CUSTOMER_CART_MANAGE_OWN) is customer
    assert role_has_permission(role, Permission.COUPONS_MANAGE) is staff


def test_part1_cart_contracts_now_registered_coupon_contracts_still_deferred():
    paths = create_app().openapi()["paths"]
    assert "get" in paths["/api/v1/customers/me/cart"]
    assert "put" in paths["/api/v1/customers/me/cart/items/{variant_id}"]
    assert "delete" in paths["/api/v1/customers/me/cart/items/{variant_id}"]
    assert "delete" in paths["/api/v1/customers/me/cart/items"]
    assert "/api/v1/admin/coupons" not in paths


def test_variant_quantity_policy_source_present():
    assert "allow_fractional_quantity" in ProductVariant.__table__.columns
    assert "price" in ProductVariant.__table__.columns


def test_server_priced_cart_line_is_precise_and_stock_guarded():
    item = {
        "variant_id": 8,
        "product_id": 4,
        "product_name": "Example",
        "variant_name": "Each",
        "unit_code": "piece",
        "quantity": "0.500",
        "unit_price": "1.99",
        "line_total": "1.00",
        "availability": "available",
        "available_quantity": "2",
    }
    line = CartItemRead(**item)
    assert line.line_total == Decimal("1.00")
    with pytest.raises(ValidationError):
        CartItemRead(**(item | {"line_total": "0.99"}))
    with pytest.raises(ValidationError):
        CartItemRead(**(item | {"available_quantity": "0.1"}))
    now = datetime.now(UTC)
    assert CartRead(
        cart_id=9, items=[line], subtotal_amount="1.00", can_checkout=True, priced_at=now
    )
    with pytest.raises(ValidationError):
        CartRead(cart_id=9, items=[line], subtotal_amount="2.00", can_checkout=True, priced_at=now)
    bad_line = CartItemRead(
        **(item | {"availability": "insufficient_stock", "available_quantity": "0.1"})
    )
    with pytest.raises(ValidationError):
        CartRead(
            cart_id=9, items=[bad_line], subtotal_amount="1.00", can_checkout=True, priced_at=now
        )
