"""MVP03 COD checkout transaction/ownership/fees/replay contract tests."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.errors import BusinessConflictError, PermissionDeniedError, ResourceNotFoundError
from app.models.audit import AuditLog
from app.models.commerce import CheckoutRequest, Order, OrderStatusHistory
from app.schemas.orders import CODCheckoutRequest, CODCheckoutResponse
from app.services.checkout import CODCheckoutService


def make_variant(*, active=True, price="21.25", fractional=False):
    category = NS(id=2, is_active=True)
    product = NS(
        id=7,
        name="Ground coffee",
        category=category,
        category_id=2,
        is_active=active,
        requires_expiry_tracking=False,
    )
    return NS(
        id=15,
        product_id=7,
        product=product,
        variant_name="Bag",
        sku="COFFEE-01",
        price=Decimal(price),
        unit_code="pack",
        package_content_quantity=Decimal("1"),
        package_content_unit_code="kg",
        allow_fractional_quantity=fractional,
        is_active=True,
    )


class FakeSession:
    def __init__(self):
        self.added = []
        self.next_id = 1000

    def add(self, obj):
        self.added.append(obj)

    def flush(self):
        for obj in self.added:
            if hasattr(obj, "id") and obj.id is None:
                obj.id = self.next_id
                self.next_id += 1
            if isinstance(obj, Order) and obj.created_at is None:
                obj.created_at = datetime.now(UTC)

    def commit(self):
        pass

    def rollback(self):
        pass


class FakeOrders:
    def __init__(self, db):
        self.db = db
        self.receipt = None

    def get_request(self, *, customer_id, key):
        return (
            self.receipt
            if self.receipt
            and self.receipt.customer_id == customer_id
            and self.receipt.idempotency_key == key
            else None
        )

    def lock_delivery_zone(self, zone_id):
        return self.db.zone if self.db.zone.id == zone_id and self.db.zone.is_active else None

    def lock_category(self, cid):
        return self.db.variant.product.category

    def lock_product(self, pid):
        return self.db.variant.product

    def add_receipt(self, receipt):
        self.receipt = receipt

    def get_for_customer(self, *, customer_id, order_id):
        return self.db.get_order(customer_id=customer_id, order_id=order_id)


class FakeCart:
    def __init__(self, db):
        self.db = db

    def get_active(self, uid, *, for_update=False):
        self.db.calls.append(("cart", uid, for_update))
        return self.db.cart if self.db.cart.status == "active" else None

    def get_available_quantities(self, ids):
        return {i: self.db.available for i in ids}


class FakeUow:
    def __init__(self):
        self.calls = []
        self.session = FakeSession()
        self.commits = 0
        self.rollbacks = 0
        self.variant = make_variant()
        self.cart = NS(
            id=31,
            status="active",
            items=[
                NS(
                    id=1,
                    variant_id=15,
                    variant=self.variant,
                    quantity=Decimal("2"),
                    created_at=datetime.now(UTC),
                )
            ],
            updated_at=None,
        )
        self.available = Decimal("7")
        self.zone = NS(
            id=12,
            is_active=True,
            minimum_order_amount=Decimal("20"),
            delivery_fee=Decimal("39.50"),
            free_delivery_threshold=Decimal("200"),
        )
        self.address = NS(
            id=8,
            user_id=31,
            recipient_name="Buyer",
            phone="01234567890",
            address_line1="Street A",
            address_line2=None,
            area="Central",
            city="Dhaka",
            postal_code="1200",
            delivery_instructions="Leave at door",
        )
        self.delivery_zone_coverages = NS()
        self.resolved = NS(serviceable=True, zone_id=12)
        self.carts = FakeCart(self)
        self.users = NS(get_active_customer_by_id_for_update=lambda uid: uid if uid == 31 else None)
        self.customer_addresses = NS(get_owned_by_id_for_update=self.get_address)
        self.inventory_writes = NS(lock_variant=self.lock_variant)
        self.inventory_allocations = NS()
        self.orders = FakeOrders(self)
        self.audit = []
        self.audit_logs = NS(add=self.audit.append)
        self.order = None

    def get_address(self, *, user_id, address_id):
        self.calls.append(("address", user_id, address_id))
        return (
            self.address
            if user_id == self.address.user_id and address_id == self.address.id
            else None
        )

    def lock_variant(self, id):
        self.calls.append(("variant", id))
        return self.variant if id == 15 else None

    def get_order(self, *, customer_id, order_id):
        return (
            self.order
            if self.order and self.order.customer_id == customer_id and self.order.id == order_id
            else None
        )

    def flush(self):
        self.session.flush()
        self.order = next((obj for obj in self.session.added if isinstance(obj, Order)), self.order)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class FakeReservations:
    def __init__(self):
        self.commands = []
        self.fail = False

    def reserve(self, command):
        if self.fail:
            raise BusinessConflictError("Not enough unreserved, sellable stock")
        self.commands.append(command)


def principal(role="customer", id=31):
    return NS(user=NS(id=id, role=role))


def payload(addr=8, note=None):
    return CODCheckoutRequest(address_id=addr, customer_note=note)


def make_service(db=None):
    db = db or FakeUow()
    svc = CODCheckoutService(uow=db)
    svc.resolver = NS(check=lambda **kwargs: db.resolved)
    svc.reservations = FakeReservations()
    return svc, db


def test_checkout_creates_pending_unpaid_cod_order_and_fefo_holds():
    svc, db = make_service()
    result = svc.place_order(
        principal=principal(), payload=payload(), idempotency_key="unique-key-123"
    )
    assert isinstance(result, CODCheckoutResponse)
    assert result.order_number.startswith("COD-")
    assert result.payment_method == "cod" and result.payment_status == "unpaid"
    assert result.status == "pending" and result.replayed is False
    assert result.subtotal_amount == Decimal("42.50")
    assert result.delivery_fee == Decimal("39.50")
    assert result.total_amount == Decimal("82.00")
    assert result.address_id == 8 and result.delivery_zone_id == 12
    assert db.cart.status == "converted" and db.commits == 1
    assert len(svc.reservations.commands) == 1
    assert svc.reservations.commands[0].quantity == Decimal("2")
    assert len(result.items) == 1 and result.items[0].sku == "COFFEE-01"
    assert db.orders.receipt.order_id == result.order_id
    assert any(isinstance(obj, OrderStatusHistory) for obj in db.session.added)
    assert any(isinstance(obj, AuditLog) for obj in db.audit)
    assert not any(obj.__class__.__name__ == "InventoryMovement" for obj in db.session.added)


def test_replay_after_cart_conversion_returns_same_order_with_no_extra_reservation():
    svc, db = make_service()
    key = "unique-key-123"
    first = svc.place_order(principal=principal(), payload=payload(), idempotency_key=key)
    again = svc.place_order(principal=principal(), payload=payload(), idempotency_key=key)
    assert again.order_id == first.order_id and again.replayed
    assert db.commits == 1 and len(svc.reservations.commands) == 1
    assert [call for call in db.calls if call[0] == "cart"] == [
        ("cart", 31, True),
        ("cart", 31, False),
    ]


def test_used_key_with_changed_payload_fails_even_after_success():
    svc, db = make_service()
    key = "unique-key-123"
    svc.place_order(principal=principal(), payload=payload(), idempotency_key=key)
    with pytest.raises(BusinessConflictError, match="different"):
        svc.place_order(principal=principal(), payload=payload(note="Changed"), idempotency_key=key)
    assert db.commits == 1


def test_second_checkout_after_conversion_with_different_key_is_blocked():
    svc, db = make_service()
    svc.place_order(principal=principal(), payload=payload(), idempotency_key="unique-key-123")
    with pytest.raises(BusinessConflictError, match="Add a product"):
        svc.place_order(principal=principal(), payload=payload(), idempotency_key="unique-key-456")
    assert db.commits == 1


def test_staff_cannot_use_customer_checkout():
    svc, db = make_service()
    with pytest.raises(PermissionDeniedError):
        svc.place_order(
            principal=principal("manager"), payload=payload(), idempotency_key="unique-key-123"
        )
    assert db.commits == 0


def test_other_customer_address_never_resolves():
    svc, db = make_service()
    with pytest.raises(ResourceNotFoundError):
        svc.place_order(
            principal=principal(), payload=payload(addr=9), idempotency_key="unique-key-123"
        )
    assert db.commits == 0 and db.rollbacks == 1


def test_missing_delivery_coverage_fails_closed():
    svc, db = make_service()
    db.resolved = NS(serviceable=False, zone_id=None)
    with pytest.raises(BusinessConflictError, match="outside"):
        svc.place_order(principal=principal(), payload=payload(), idempotency_key="unique-key-123")
    assert db.commits == 0


def test_zone_minimum_enforced():
    svc, db = make_service()
    db.zone.minimum_order_amount = Decimal("50.00")
    with pytest.raises(BusinessConflictError, match="minimum"):
        svc.place_order(principal=principal(), payload=payload(), idempotency_key="unique-key-123")


def test_zero_delivery_fee_at_explicit_configured_threshold():
    svc, db = make_service()
    db.zone.free_delivery_threshold = Decimal("40")
    result = svc.place_order(
        principal=principal(), payload=payload(), idempotency_key="unique-key-123"
    )
    assert result.delivery_fee == 0 and result.total_amount == Decimal("42.50")


def test_unsafe_cart_is_rejected_before_order_creation():
    svc, db = make_service()
    db.available = Decimal("1")
    with pytest.raises(BusinessConflictError, match="stock"):
        svc.place_order(principal=principal(), payload=payload(), idempotency_key="unique-key-123")
    assert not any(isinstance(obj, Order) for obj in db.session.added)


def test_stock_hold_failure_rolls_back_entire_checkout():
    svc, db = make_service()
    svc.reservations.fail = True
    with pytest.raises(BusinessConflictError, match="unreserved"):
        svc.place_order(principal=principal(), payload=payload(), idempotency_key="unique-key-123")
    assert db.commits == 0 and db.rollbacks == 1
    assert db.orders.receipt is None
    assert db.cart.status == "active"  # changes only occur after all holds succeed


def test_schema_refuses_browser_submitted_price_or_customer_id():
    for forbidden in ({"customer_id": 999}, {"total_amount": "0.01"}, {"payment_method": "card"}):
        with pytest.raises(ValidationError):
            CODCheckoutRequest(address_id=8, **forbidden)


def test_sane_key_and_currency_contract():
    svc, db = make_service()
    for bad in ("abc", "!bad-key-123", "has a space", "a" * 129):
        with pytest.raises(BusinessConflictError):
            svc.place_order(principal=principal(), payload=payload(), idempotency_key=bad)
    assert db.commits == 0


def test_checkout_receipts_have_customer_scoped_unique_key_and_order_fk():
    tab = CheckoutRequest.__table__
    unique = {
        tuple(c.columns.keys())
        for c in tab.constraints
        if c.__class__.__name__ == "UniqueConstraint"
    }
    assert ("customer_id", "idempotency_key") in unique
    assert "order_id" in tab.columns and tab.columns["order_id"].unique


def test_migration_and_reference_sql_mention_receipt_table():
    root = Path(__file__).resolve().parents[2]
    revision = (root / "backend/alembic/versions/0011_mvp_cod_checkout_requests.py").read_text()
    ddl = (root / "database/postgresql/013_mvp_cod_checkout_requests.sql").read_text()
    assert 'down_revision = "0010_inventory_operation_requests"' in revision
    assert '"checkout_requests"' in revision and "CREATE TABLE checkout_requests" in ddl


def test_api_requires_bearer_and_valid_idempotency_key():
    from app.main import create_app

    app = create_app()
    from app.dependencies import get_session_service

    app.dependency_overrides[get_session_service] = lambda: object()
    client = TestClient(app)
    response = client.post(
        "/api/v1/customers/me/checkout",
        json={"address_id": 8},
        headers={"Idempotency-Key": "unique-key-123"},
    )
    assert response.status_code == 401
    response = client.post("/api/v1/customers/me/checkout", json={"address_id": 8})
    assert response.status_code == 401


def test_api_success_is_private_and_replay_is_200():
    from app.dependencies import (
        get_cod_checkout_service,
        get_current_principal,
    )
    from app.main import create_app

    app = create_app()
    svc, db = make_service()
    app.dependency_overrides[get_current_principal] = lambda: principal()
    app.dependency_overrides[get_cod_checkout_service] = lambda: svc
    client = TestClient(app)
    headers = {"Idempotency-Key": "unique-key-123", "Authorization": "Bearer test"}
    response = client.post("/api/v1/customers/me/checkout", json={"address_id": 8}, headers=headers)
    assert response.status_code == 201, response.text
    assert response.headers.get("cache-control") == "private, no-store"
    assert response.headers.get("idempotent-replayed") == "false"
    second = client.post("/api/v1/customers/me/checkout", json={"address_id": 8}, headers=headers)
    assert second.status_code == 200, second.text
    assert second.headers.get("idempotent-replayed") == "true"
    assert second.json()["order_id"] == response.json()["order_id"]


def test_checkout_recomputes_latest_product_price_not_client_quote():
    svc, db = make_service()
    db.variant.price = Decimal("25.00")  # changed since the earlier cart GET
    result = svc.place_order(
        principal=principal(), payload=payload(), idempotency_key="repriced-order-123"
    )
    assert result.subtotal_amount == Decimal("50.00")
    assert result.total_amount == Decimal("89.50")
    assert result.items[0].unit_price == Decimal("25.00")


def test_inactive_product_and_zero_price_cannot_be_ordered():
    for change in ("product", "zero", "category"):
        svc, db = make_service()
        if change == "product":
            db.variant.product.is_active = False
        if change == "zero":
            db.variant.price = Decimal("0.00")
        if change == "category":
            db.variant.product.category.is_active = False
        with pytest.raises(BusinessConflictError):
            svc.place_order(
                principal=principal(), payload=payload(), idempotency_key="blocked-item-123"
            )
        assert db.commits == 0


def test_missing_or_disabled_delivery_zone_blocks_order():
    svc, db = make_service()
    db.zone.is_active = False
    with pytest.raises(BusinessConflictError, match="Delivery is not available"):
        svc.place_order(
            principal=principal(), payload=payload(), idempotency_key="disabled-zone-123"
        )
    assert db.commits == 0


def test_http_staff_role_rejected_and_body_cannot_choose_other_customer():
    from app.dependencies import get_cod_checkout_service, get_current_principal
    from app.main import create_app

    app = create_app()
    svc, db = make_service()
    app.dependency_overrides[get_current_principal] = lambda: principal(role="manager")
    app.dependency_overrides[get_cod_checkout_service] = lambda: svc
    client = TestClient(app)
    headers = {"Authorization": "Bearer test", "Idempotency-Key": "staff-order-123"}
    r = client.post("/api/v1/customers/me/checkout", json={"address_id": 8}, headers=headers)
    assert r.status_code == 403 and db.commits == 0
    assert r.headers.get("cache-control") == "private, no-store"
    app.dependency_overrides[get_current_principal] = lambda: principal()
    invalid = client.post(
        "/api/v1/customers/me/checkout", json={"address_id": 8, "customer_id": 999}, headers=headers
    )
    assert invalid.status_code == 422
    no_key = client.post(
        "/api/v1/customers/me/checkout",
        json={"address_id": 8},
        headers={"Authorization": "Bearer test"},
    )
    assert no_key.status_code == 422
    assert db.commits == 0


def test_old_checkout_key_cannot_be_reused_for_new_populated_cart():
    svc, db = make_service()
    key = "same-old-key-123"
    svc.place_order(principal=principal(), payload=payload(), idempotency_key=key)
    db.cart = NS(
        id=88,
        status="active",
        items=[
            NS(
                id=1,
                variant_id=15,
                variant=db.variant,
                quantity=Decimal("1"),
                created_at=datetime.now(UTC),
            )
        ],
        updated_at=None,
    )
    with pytest.raises(BusinessConflictError, match="new checkout key"):
        svc.place_order(principal=principal(), payload=payload(), idempotency_key=key)
    assert db.commits == 1
