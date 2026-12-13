"""MVP-01 cart tests: server pricing, authenticated ownership, and HTTP contracts."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.dependencies import get_current_principal, get_customer_cart_service, get_session_service
from app.errors import BusinessConflictError, ResourceNotFoundError
from app.schemas.cart import CartItemUpsertRequest, CartRead
from app.services.customer_cart import CustomerCartService


def principal(user_id=31, role="customer"):
    return SimpleNamespace(user=SimpleNamespace(id=user_id, role=role, is_active=True))


def variant(variant_id=91, *, price="19.99", fractional=False, active=True, category_active=True):
    return SimpleNamespace(
        id=variant_id,
        product_id=4,
        variant_name="1 unit",
        unit_code="piece",
        allow_fractional_quantity=fractional,
        is_active=active,
        price=Decimal(price),
        product=SimpleNamespace(
            id=4, name="Rice", is_active=True, category=SimpleNamespace(is_active=category_active)
        ),
    )


class FakeCartRepository:
    def __init__(self):
        self.cart = None
        self.variants = {91: variant(), 92: variant(92, fractional=True, price="1.99")}
        self.available = {91: Decimal("20"), 92: Decimal("20")}
        self.calls = []

    def get_active(self, user_id, *, for_update=False):
        self.calls.append(("get_active", user_id, for_update))
        return self.cart

    def get_variant(self, variant_id):
        self.calls.append(("get_variant", variant_id))
        return self.variants.get(variant_id)

    def get_available_quantities(self, ids):
        return {i: self.available.get(i, Decimal("0")) for i in ids}

    def create(self, user_id):
        self.calls.append(("create", user_id))
        self.cart = SimpleNamespace(
            id=200, user_id=user_id, status="active", items=[], updated_at=None
        )
        return self.cart

    def add_line(self, cart, variant_obj, quantity):
        self.calls.append(("add", variant_obj.id, quantity))
        cart.items.append(
            SimpleNamespace(
                id=len(cart.items) + 1,
                variant_id=variant_obj.id,
                variant=variant_obj,
                quantity=quantity,
                created_at=datetime.now(UTC),
                updated_at=None,
            )
        )

    def set_quantity(self, line, quantity):
        self.calls.append(("set", line.variant_id, quantity))
        line.quantity = quantity

    def remove_line(self, cart, line):
        self.calls.append(("remove", line.variant_id))
        cart.items.remove(line)

    def clear(self, cart):
        self.calls.append(("clear",))
        cart.items.clear()


class FakeUow:
    def __init__(self):
        self.carts = FakeCartRepository()
        self.lock_calls = []
        self.active = True
        self.commit_count = 0
        self.rollback_count = 0
        self.audit_events = []
        self.users = SimpleNamespace(
            get_active_customer_by_id=lambda user_id: user_id if self.active else None,
            get_active_customer_by_id_for_update=self.lock_user,
        )
        self.audit_logs = SimpleNamespace(add=self.audit_events.append)

    def lock_user(self, user_id):
        self.lock_calls.append(user_id)
        return user_id if self.active else None

    def flush(self):
        pass

    def commit(self):
        self.commit_count += 1

    def rollback(self):
        self.rollback_count += 1


def service():
    uow = FakeUow()
    return CustomerCartService(uow=uow), uow


def test_get_empty_is_ephemeral_read_only():
    cart, uow = service()
    response = cart.get_cart(principal=principal())
    assert response.cart_id is None and response.items == []
    assert response.subtotal_amount == 0 and response.can_checkout is False
    assert uow.commit_count == 0 and uow.lock_calls == []
    assert all(call[0] != "create" for call in uow.carts.calls)


def test_first_put_creates_and_prices_with_server_variant_only():
    cart, uow = service()
    result = cart.set_item(
        principal=principal(), variant_id=91, payload=CartItemUpsertRequest(quantity="2")
    )
    assert result.cart_id == 200
    assert result.items[0].line_total == Decimal("39.98")
    assert result.subtotal_amount == Decimal("39.98")
    assert result.can_checkout is True
    assert uow.lock_calls == [31] and uow.commit_count == 1
    assert uow.audit_events[0].actor_user_id == 31
    assert uow.audit_events[0].after_data == {"line_count": 1}
    assert uow.carts.calls.index(("create", 31)) > uow.carts.calls.index(("get_active", 31, True))


def test_absolute_put_is_retry_safe_and_does_not_add_another_line():
    cart, uow = service()
    for _ in range(3):
        r = cart.set_item(
            principal=principal(), variant_id=91, payload=CartItemUpsertRequest(quantity="2.000")
        )
    assert r.items[0].quantity == 2 and len(uow.carts.cart.items) == 1
    assert len([c for c in uow.carts.calls if c[0] == "add"]) == 1
    assert len(uow.audit_events) == 1


def test_fractional_rule_and_accurate_money_rounding():
    cart, uow = service()
    with pytest.raises(BusinessConflictError):
        cart.set_item(
            principal=principal(), variant_id=91, payload=CartItemUpsertRequest(quantity="0.500")
        )
    assert uow.carts.cart is None and uow.rollback_count == 1
    result = cart.set_item(
        principal=principal(), variant_id=92, payload=CartItemUpsertRequest(quantity="0.500")
    )
    assert result.subtotal_amount == Decimal("1.00")


def test_inactive_variants_rejected_without_cart_creation():
    cart, uow = service()
    uow.carts.variants[91] = variant(active=False)
    with pytest.raises(BusinessConflictError):
        cart.set_item(
            principal=principal(), variant_id=91, payload=CartItemUpsertRequest(quantity=1)
        )
    assert uow.carts.cart is None
    uow.carts.variants[91] = variant(category_active=False)
    with pytest.raises(BusinessConflictError):
        cart.set_item(
            principal=principal(), variant_id=91, payload=CartItemUpsertRequest(quantity=1)
        )


def test_quantity_and_stock_status_are_recomputed_for_existing_cart():
    cart, uow = service()
    cart.set_item(principal=principal(), variant_id=91, payload=CartItemUpsertRequest(quantity="2"))
    uow.carts.available[91] = Decimal("1")
    current = cart.get_cart(principal=principal())
    assert current.items[0].availability == "insufficient_stock"
    assert not current.can_checkout
    uow.carts.available[91] = Decimal("0")
    assert cart.get_cart(principal=principal()).items[0].availability == "out_of_stock"
    uow.carts.variants[91].product.is_active = False
    assert cart.get_cart(principal=principal()).items[0].availability == "inactive"


def test_remove_repeat_safe_and_clear_does_not_create_cart():
    cart, uow = service()
    cart.delete_item(principal=principal(), variant_id=91)
    cart.clear_cart(principal=principal())
    assert uow.carts.cart is None
    cart.set_item(principal=principal(), variant_id=91, payload=CartItemUpsertRequest(quantity=2))
    assert cart.delete_item(principal=principal(), variant_id=91).items == []
    assert cart.delete_item(principal=principal(), variant_id=91).items == []
    assert cart.clear_cart(principal=principal()).items == []
    assert len(uow.audit_events) == 2


def test_no_cart_access_for_staff_and_inactive_users():
    cart, uow = service()
    for role in ["support", "inventory", "manager", "super_admin"]:
        with pytest.raises(Exception) as exc:
            cart.get_cart(principal=principal(role=role))
        assert getattr(exc.value, "status_code", None) == 403
    uow.active = False
    with pytest.raises(ResourceNotFoundError):
        cart.get_cart(principal=principal())


def test_other_customer_cart_not_selected():
    cart, uow = service()
    cart.set_item(
        principal=principal(user_id=31), variant_id=91, payload=CartItemUpsertRequest(quantity=1)
    )
    # A correct repository always scopes the active-cart query by user ID.
    assert ("get_active", 31, True) in uow.carts.calls
    assert ("get_active", 31, False) not in uow.carts.calls


def test_missing_variant_404_and_no_create():
    cart, uow = service()
    with pytest.raises(ResourceNotFoundError):
        cart.set_item(
            principal=principal(), variant_id=999, payload=CartItemUpsertRequest(quantity=1)
        )
    assert uow.carts.cart is None


class StubService:
    def __init__(self):
        self.actions = []

    def _result(self):
        return CartRead(cart_id=None, items=[], priced_at=datetime.now(UTC))

    def get_cart(self, *, principal):
        self.actions.append(("get", principal.user.id))
        return self._result()

    def set_item(self, *, principal, variant_id, payload):
        self.actions.append(("put", principal.user.id, variant_id, payload.quantity))
        return self._result()

    def delete_item(self, *, principal, variant_id):
        self.actions.append(("delete", principal.user.id, variant_id))
        return self._result()

    def clear_cart(self, *, principal):
        self.actions.append(("clear", principal.user.id))
        return self._result()


def setup_auth(app, fake, role="customer"):
    app.dependency_overrides[get_current_principal] = lambda: principal(role=role)
    app.dependency_overrides[get_customer_cart_service] = lambda: fake


def test_api_all_four_routes_private_headers_and_principal(app):
    fake = StubService()
    setup_auth(app, fake)
    with TestClient(app) as client:
        responses = [
            client.get("/api/v1/customers/me/cart"),
            client.put("/api/v1/customers/me/cart/items/91", json={"quantity": "2"}),
            client.delete("/api/v1/customers/me/cart/items/91"),
            client.delete("/api/v1/customers/me/cart/items"),
        ]
    assert [r.status_code for r in responses] == [200, 200, 200, 200]
    assert all(r.headers.get("cache-control") == "private, no-store" for r in responses)
    assert all("cart_id" in r.json() for r in responses)
    assert fake.actions == [
        ("get", 31),
        ("put", 31, 91, Decimal("2")),
        ("delete", 31, 91),
        ("clear", 31),
    ]
    app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["manager", "inventory", "support", "super_admin"])
def test_http_staff_role_cannot_access_cart(app, role):
    fake = StubService()
    setup_auth(app, fake, role)
    with TestClient(app) as client:
        responses = [
            client.get("/api/v1/customers/me/cart"),
            client.put("/api/v1/customers/me/cart/items/91", json={"quantity": "1"}),
            client.delete("/api/v1/customers/me/cart/items/91"),
            client.delete("/api/v1/customers/me/cart/items"),
        ]
    assert all(r.status_code == 403 for r in responses)
    assert fake.actions == []
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "body",
    [
        {"quantity": "1", "user_id": 999},
        {"quantity": 0.5},
        {"quantity": "-1"},
        {"quantity": "1", "unit_price": "0"},
    ],
)
def test_http_rejects_injected_or_invalid_cart_payload(app, body):
    fake = StubService()
    setup_auth(app, fake)
    with TestClient(app) as client:
        response = client.put("/api/v1/customers/me/cart/items/91", json=body)
    assert response.status_code == 422
    assert not fake.actions
    app.dependency_overrides.clear()


def test_http_requires_bearer_session(app):
    app.dependency_overrides[get_session_service] = lambda: object()
    with TestClient(app) as client:
        response = client.get("/api/v1/customers/me/cart")
    assert response.status_code == 401
    app.dependency_overrides.clear()


def test_openapi_exposes_cart_not_coupon(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert "get" in paths["/api/v1/customers/me/cart"]
    assert "put" in paths["/api/v1/customers/me/cart/items/{variant_id}"]
    assert "delete" in paths["/api/v1/customers/me/cart/items/{variant_id}"]
    assert "delete" in paths["/api/v1/customers/me/cart/items"]
    assert "/api/v1/admin/coupons" not in paths
