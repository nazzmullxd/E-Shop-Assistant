"""Phase 10 Part 1 planned contract/security assertions (no live endpoints)."""

from __future__ import annotations

from datetime import datetime, timezone, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError
from sqlalchemy import CheckConstraint, Index, UniqueConstraint

from app.main import create_app
from app.models.catalog import ProductVariant
from app.models.commerce import Cart, CartItem, Coupon, CouponRedemption
from app.schemas.cart_coupon_contracts import (
    CartItemUpsertRequest, CartItemRead, CartRead, CouponCreateRequest, CouponListQuery, CouponAdminRead, CouponAdminListRead,
    CouponPreviewRead, CouponPreviewRequest, CouponUpdateRequest,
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
    assert {"usage_limit", "per_user_limit", "used_count", "starts_at", "ends_at", "is_active"} <= set(Coupon.__table__.columns.keys())
    assert "order_id" in CouponRedemption.__table__.columns.keys()
    assert CouponRedemption.__table__.c.order_id.unique
    assert any(i.name == "uq_coupons_code_normalized" for i in Coupon.__table__.indexes)
    assert any(isinstance(c, CheckConstraint) and c.name.endswith("percentage_max_100") for c in Coupon.__table__.constraints)
    # The staff-only detail response is a projection of real persisted columns.
    assert set(CouponAdminRead.model_fields) <= set(Coupon.__table__.columns.keys())
    assert CouponAdminListRead(data=[], page=1, page_size=20, total_items=0)


@pytest.mark.parametrize("value", ["1", "0.125", 2, Decimal("3.000"), "999999999.999"])
def test_upsert_accepts_exact_positive_quantities(value):
    req = CartItemUpsertRequest(quantity=value)
    assert req.quantity > 0
    assert req.quantity.as_tuple().exponent >= -3


@pytest.mark.parametrize("value", ["0", "-1", "1.0001", "9999999999", "NaN", "Infinity", 0.2, True, None])
def test_upsert_rejects_invalid_or_imprecise_quantities(value):
    with pytest.raises(ValidationError):
        CartItemUpsertRequest(quantity=value)


@pytest.mark.parametrize("body", [
    {"quantity": "1", "customer_id": 77},
    {"quantity": "1", "cart_id": 66},
    {"quantity": "1", "variant_id": 99},
    {"quantity": "1", "unit_price": "0.01"},
    {"quantity": "1", "subtotal_amount": "0.00"},
])
def test_cart_write_contract_rejects_foreign_identity_and_browser_prices(body):
    with pytest.raises(ValidationError):
        CartItemUpsertRequest(**body)


def test_empty_cart_response_has_safe_ephemeral_projection():
    now = datetime.now(timezone.utc)
    result = CartRead(cart_id=None, items=[], priced_at=now)
    assert result.status == "active" and result.currency == "BDT"
    assert result.subtotal_amount == 0 and not result.can_checkout
    with pytest.raises(ValidationError):
        CartRead(cart_id=None, items=[], can_checkout=True, priced_at=now)
    with pytest.raises(ValidationError):
        CartRead(cart_id=None, items=[], priced_at=now.replace(tzinfo=None))


def _coupon(**overrides):
    base = {"code": "  Save-10 ", "discount_type": "percentage", "discount_value": "10.00"}
    base.update(overrides)
    return base


def test_coupon_create_normalizes_code_and_defaults_inactive():
    c = CouponCreateRequest(**_coupon())
    assert c.code == "SAVE-10"
    assert c.is_active is False
    assert c.minimum_order_amount == Decimal("0")


@pytest.mark.parametrize("code", [" ", "  foo bar ", "a/12", "coupon😀", "x" * 61, "ünicode"])
def test_coupon_create_rejects_unsafe_codes(code):
    with pytest.raises(ValidationError):
        CouponCreateRequest(**_coupon(code=code))


@pytest.mark.parametrize("overrides", [
    {"discount_type": "percentage", "discount_value": "100.01"},
    {"discount_type": "percentage", "discount_value": "0"},
    {"discount_type": "fixed", "discount_value": "-1"},
    {"discount_type": "percentage", "discount_value": "10.123"},
    {"discount_type": "percentage", "discount_value": float(10.5)},
    {"minimum_order_amount": "-1"},
    {"minimum_order_amount": float(10.25)},
    {"usage_limit": 0},
    {"per_user_limit": -1},
    {"customer_id": 5},
    {"used_count": 42},
])
def test_coupon_create_rejects_invalid_amounts_counts_and_identity(overrides):
    with pytest.raises(ValidationError):
        CouponCreateRequest(**_coupon(**overrides))


def test_coupon_create_requires_timezone_aware_valid_window():
    begin = datetime(2026, 11, 19, tzinfo=timezone.utc)
    assert CouponCreateRequest(**_coupon(starts_at=begin, ends_at=begin + timedelta(hours=1)))
    for invalid in [
        {"starts_at": begin.replace(tzinfo=None)},
        {"starts_at": begin, "ends_at": begin},
        {"starts_at": begin, "ends_at": begin - timedelta(seconds=1)},
        {"ends_at": begin.replace(tzinfo=None)},
    ]:
        with pytest.raises(ValidationError):
            CouponCreateRequest(**_coupon(**invalid))


def test_coupon_patch_supports_nullable_clear_but_not_required_nulls():
    assert CouponUpdateRequest(ends_at=None).model_fields_set == {"ends_at"}
    assert CouponUpdateRequest(description=None).model_fields_set == {"description"}
    for field in ("code", "discount_type", "discount_value", "minimum_order_amount", "is_active"):
        with pytest.raises(ValidationError):
            CouponUpdateRequest(**{field: None})
    with pytest.raises(ValidationError):
        CouponUpdateRequest()
    with pytest.raises(ValidationError):
        CouponUpdateRequest(used_count=3)


def test_coupon_patch_requires_merged_record_validation_in_future_service():
    patch = CouponUpdateRequest(discount_type="percentage")
    assert patch.discount_value is None
    assert patch.model_fields_set == {"discount_type"}
    with pytest.raises(ValidationError):
        CouponUpdateRequest(discount_type="percentage", discount_value="200")


@pytest.mark.parametrize("body", [
    {"code": "SAVE10", "customer_id": 2},
    {"code": "SAVE10", "cart_id": 3},
    {"code": "SAVE10", "subtotal_amount": "1.00"},
    {"code": "SAVE10", "discount_amount": "999"},
    {"code": "SAVE10", "order_id": 4},
    {"code": "SAVE10", "redeem": True},
])
def test_preview_accepts_only_code(body):
    with pytest.raises(ValidationError):
        CouponPreviewRequest(**body)


def test_preview_normalizes_code_and_amount_invariants():
    quote = CouponPreviewRead(
        eligible=True, subtotal_amount="75.00", discount_amount="5.00",
        total_amount="70.00", quoted_at=datetime.now(timezone.utc),
    )
    assert quote.currency == "BDT"
    assert CouponPreviewRequest(code="  flash_20  ").code == "FLASH_20"
    with pytest.raises(ValidationError):
        CouponPreviewRead(eligible=True, subtotal_amount="10", discount_amount="11", total_amount="0", quoted_at=datetime.now(timezone.utc))
    with pytest.raises(ValidationError):
        CouponPreviewRead(eligible=True, subtotal_amount="10", discount_amount="1", total_amount="10", quoted_at=datetime.now(timezone.utc))
    with pytest.raises(ValidationError):
        CouponPreviewRead(eligible=False, reason="invalid_or_unavailable", subtotal_amount="10", discount_amount="1", total_amount="9", quoted_at=datetime.now(timezone.utc))
    with pytest.raises(ValidationError):
        CouponPreviewRead(eligible=False, subtotal_amount="10", discount_amount="0", total_amount="10", quoted_at=datetime.now(timezone.utc))
    with pytest.raises(ValidationError):
        CouponPreviewRead(eligible=False, reason="invalid_or_unavailable", subtotal_amount="10", discount_amount="0", total_amount="10", quoted_at=datetime.now(timezone.utc).replace(tzinfo=None))


@pytest.mark.parametrize("page,size", [(0,20), (1,0), (1,101), (100001,20)])
def test_admin_coupon_list_has_bounded_pagination(page,size):
    with pytest.raises(ValidationError):
        CouponListQuery(page=page,page_size=size)


@pytest.mark.parametrize("role,customer,staff", [
    ("customer", True, False), ("support", False, False),
    ("inventory", False, False), ("manager", False, True),
    ("super_admin", False, True), ("unknown", False, False),
])
def test_existing_permissions_enforce_customer_and_staff_boundary(role,customer,staff):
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
        "variant_id": 8, "product_id": 4, "product_name": "Example", "variant_name": "Each",
        "unit_code": "piece", "quantity": "0.500", "unit_price": "1.99",
        "line_total": "1.00", "availability": "available", "available_quantity": "2",
    }
    line = CartItemRead(**item)
    assert line.line_total == Decimal("1.00")
    with pytest.raises(ValidationError):
        CartItemRead(**(item | {"line_total": "0.99"}))
    with pytest.raises(ValidationError):
        CartItemRead(**(item | {"available_quantity": "0.1"}))
    now = datetime.now(timezone.utc)
    assert CartRead(cart_id=9, items=[line], subtotal_amount="1.00", can_checkout=True, priced_at=now)
    with pytest.raises(ValidationError):
        CartRead(cart_id=9, items=[line], subtotal_amount="2.00", can_checkout=True, priced_at=now)
    bad_line = CartItemRead(**(item | {"availability": "insufficient_stock", "available_quantity": "0.1"}))
    with pytest.raises(ValidationError):
        CartRead(cart_id=9, items=[bad_line], subtotal_amount="1.00", can_checkout=True, priced_at=now)


def test_preview_eligible_requires_positive_discount():
    with pytest.raises(ValidationError):
        CouponPreviewRead(eligible=True, subtotal_amount="10.00", discount_amount="0.00",
                          total_amount="10.00", quoted_at=datetime.now(timezone.utc))
