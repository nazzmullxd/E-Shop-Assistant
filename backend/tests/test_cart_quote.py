"""MVP-02: customer-only, read-only merchandise cart quote and checkout blockers."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from test_customer_cart import principal, service, setup_auth

from app.errors import PermissionDeniedError, ResourceNotFoundError
from app.schemas.cart import (
    CartItemUpsertRequest,
    CartQuoteBlocker,
    CartQuoteRead,
)


def test_empty_quote_is_read_only_and_shows_specific_blocker():
    cart, uow = service()
    quote = cart.get_quote(principal=principal())
    assert quote.cart_id is None and quote.items == []
    assert quote.currency == "BDT" and quote.subtotal_amount == Decimal("0.00")
    assert not quote.can_checkout and not quote.delivery_fee_included
    assert [(b.code, b.variant_id) for b in quote.blockers] == [("empty_cart", None)]
    assert quote.priced_at.tzinfo is not None
    assert uow.commit_count == 0 and uow.audit_events == [] and uow.lock_calls == []
    assert not any(call[0] == "create" for call in uow.carts.calls)


def test_quote_reprices_live_without_changing_saved_cart():
    cart, uow = service()
    cart.set_item(principal=principal(), variant_id=91, payload=CartItemUpsertRequest(quantity="2"))
    commits = uow.commit_count
    events = len(uow.audit_events)
    uow.carts.variants[91].price = Decimal("25.35")
    quote = cart.get_quote(principal=principal())
    assert quote.can_checkout and quote.blockers == []
    assert quote.items[0].unit_price == Decimal("25.35")
    assert quote.items[0].line_total == Decimal("50.70")
    assert quote.subtotal_amount == Decimal("50.70")
    assert cart.get_cart(principal=principal()).subtotal_amount == quote.subtotal_amount
    assert uow.commit_count == commits and len(uow.audit_events) == events
    assert quote.items[0].available_quantity == Decimal("20")


def test_quote_uses_per_line_decimal_half_up_rounding():
    cart, uow = service()
    cart.set_item(
        principal=principal(), variant_id=92, payload=CartItemUpsertRequest(quantity="0.500")
    )
    cart.set_item(principal=principal(), variant_id=91, payload=CartItemUpsertRequest(quantity="2"))
    quote = cart.get_quote(principal=principal())
    assert [line.line_total for line in quote.items] == [Decimal("1.00"), Decimal("39.98")]
    assert quote.subtotal_amount == Decimal("40.98")
    assert quote.can_checkout


@pytest.mark.parametrize(
    "remaining,status,blocker",
    [
        ("0", "out_of_stock", "out_of_stock"),
        ("1.500", "insufficient_stock", "insufficient_stock"),
        ("2", "available", None),
    ],
)
def test_stock_recheck_never_reserves_or_changes_inventory(remaining, status, blocker):
    cart, uow = service()
    cart.set_item(principal=principal(), variant_id=91, payload=CartItemUpsertRequest(quantity="2"))
    uow.carts.available[91] = Decimal(remaining)
    quote = cart.get_quote(principal=principal())
    assert quote.items[0].availability == status
    assert quote.items[0].available_quantity == Decimal(remaining)
    assert quote.can_checkout is (blocker is None)
    assert [b.code for b in quote.blockers] == ([blocker] if blocker else [])
    assert uow.carts.available[91] == Decimal(remaining)


@pytest.mark.parametrize("change", ["variant", "product", "category"])
def test_quote_flags_previously_added_but_now_inactive_products(change):
    cart, uow = service()
    cart.set_item(principal=principal(), variant_id=91, payload=CartItemUpsertRequest(quantity="1"))
    current = uow.carts.variants[91]
    if change == "variant":
        current.is_active = False
    elif change == "product":
        current.product.is_active = False
    else:
        current.product.category.is_active = False
    quote = cart.get_quote(principal=principal())
    assert quote.items[0].availability == "inactive"
    assert not quote.can_checkout
    assert [b.code for b in quote.blockers] == ["inactive_product"]


def test_existing_fractional_line_becomes_ineligible_when_variant_policy_changes():
    cart, uow = service()
    cart.set_item(
        principal=principal(), variant_id=92, payload=CartItemUpsertRequest(quantity="0.5")
    )
    uow.carts.variants[92].allow_fractional_quantity = False
    quote = cart.get_quote(principal=principal())
    assert quote.items[0].availability == "available"
    assert [b.code for b in quote.blockers] == ["invalid_quantity"]
    assert not quote.can_checkout and not cart.get_cart(principal=principal()).can_checkout
    # Customer can fix an invalid historical quantity using the existing absolute PUT.
    cart.set_item(principal=principal(), variant_id=92, payload=CartItemUpsertRequest(quantity="1"))
    assert cart.get_quote(principal=principal()).can_checkout


def test_zero_priced_item_fails_closed_until_cod_policy_is_defined():
    cart, uow = service()
    uow.carts.variants[91].price = Decimal("0.00")
    cart.set_item(principal=principal(), variant_id=91, payload=CartItemUpsertRequest(quantity="1"))
    quote = cart.get_quote(principal=principal())
    assert quote.items[0].unit_price == Decimal("0")
    assert quote.subtotal_amount == Decimal("0")
    assert [b.code for b in quote.blockers] == ["unpriced_item"]
    assert not quote.can_checkout and not cart.get_cart(principal=principal()).can_checkout


def test_multiple_blockers_are_deterministic_and_variant_scoped():
    cart, uow = service()
    cart.set_item(
        principal=principal(), variant_id=92, payload=CartItemUpsertRequest(quantity="0.5")
    )
    cart.set_item(principal=principal(), variant_id=91, payload=CartItemUpsertRequest(quantity="1"))
    uow.carts.variants[92].allow_fractional_quantity = False
    uow.carts.variants[92].price = Decimal("0.00")
    uow.carts.available[92] = Decimal("0")
    uow.carts.variants[91].product.is_active = False
    quote = cart.get_quote(principal=principal())
    assert [(b.variant_id, b.code) for b in quote.blockers] == [
        (92, "out_of_stock"),
        (92, "invalid_quantity"),
        (92, "unpriced_item"),
        (91, "inactive_product"),
    ]
    assert not quote.can_checkout


def test_quote_rejects_staff_inactive_customer_and_scopes_owner():
    cart, uow = service()
    for role in ["manager", "inventory", "support", "super_admin"]:
        with pytest.raises(PermissionDeniedError) as exc:
            cart.get_quote(principal=principal(role=role))
        assert getattr(exc.value, "status_code", None) == 403
    uow.active = False
    with pytest.raises(ResourceNotFoundError):
        cart.get_quote(principal=principal())
    uow.active = True
    cart.get_quote(principal=principal(user_id=47))
    assert ("get_active", 47, False) in uow.carts.calls
    assert all(call[1] == 47 for call in uow.carts.calls if call[0] == "get_active")


def test_quote_schema_rejects_inconsistent_readiness_and_bad_blocker_references():
    now = datetime.now(UTC)
    with pytest.raises(ValidationError):
        CartQuoteRead(
            items=[],
            can_checkout=True,
            priced_at=now,
            blockers=[CartQuoteBlocker(code="empty_cart", message="Empty")],
        )
    with pytest.raises(ValidationError):
        CartQuoteRead(items=[], can_checkout=False, priced_at=now, blockers=[])
    with pytest.raises(ValidationError):
        CartQuoteBlocker(code="empty_cart", variant_id=9, message="Empty")
    with pytest.raises(ValidationError):
        CartQuoteBlocker(code="out_of_stock", message="Stock unavailable")


class StubQuoteService:
    def __init__(self):
        self.calls = []

    def get_quote(self, *, principal):
        self.calls.append(principal.user.id)
        return CartQuoteRead(
            priced_at=datetime.now(UTC),
            blockers=[CartQuoteBlocker(code="empty_cart", message="Add an item.")],
        )


def test_quote_http_is_customer_only_no_store_and_exposes_no_internal_data(app):
    fake = StubQuoteService()
    setup_auth(app, fake)
    with TestClient(app) as client:
        response = client.get("/api/v1/customers/me/cart/quote")
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "private, no-store"
        assert response.headers["Pragma"] == "no-cache"
        body = response.json()
        assert body["blockers"][0]["code"] == "empty_cart"
        assert body["delivery_fee_included"] is False
        assert "coupon" not in body and "customer_id" not in body and "user_id" not in body
    assert fake.calls == [31]
    app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["manager", "inventory", "support", "super_admin"])
def test_quote_http_denies_noncustomer_roles(app, role):
    fake = StubQuoteService()
    setup_auth(app, fake, role)
    with TestClient(app) as client:
        response = client.get("/api/v1/customers/me/cart/quote")
    assert response.status_code == 403
    assert response.headers["Cache-Control"] == "private, no-store"
    assert fake.calls == []
    app.dependency_overrides.clear()


def test_quote_route_is_read_only_in_openapi(app):
    operations = app.openapi()["paths"]["/api/v1/customers/me/cart/quote"]
    assert set(operations) == {"get"}
    schema = operations["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert schema["$ref"] == "#/components/schemas/CartQuoteRead"
