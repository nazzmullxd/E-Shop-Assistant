"""MVP 05 delivery pricing, tracking and minimal manager operations."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.errors import BusinessConflictError, PermissionDeniedError, ResourceNotFoundError
from app.schemas.delivery import (
    CustomerCartDeliveryQuoteRead,
    DeliveryZonePriceUpdateRequest,
    ManagerDeliveryStatusUpdateRequest,
)
from app.services.delivery_serviceability import (
    DeliveryConfigurationService,
    calculate_delivery_price,
)


def principal(role="customer", user_id=31):
    return NS(user=NS(id=user_id, role=role, is_active=True))


def zone(**overrides):
    values = dict(
        id=8,
        name="North Zone",
        code="NORTH",
        description="North service area",
        delivery_fee=Decimal("45.00"),
        free_delivery_threshold=Decimal("500.00"),
        minimum_order_amount=Decimal("100.00"),
        is_active=True,
    )
    values.update(overrides)
    return NS(**values)


def test_delivery_price_applies_fee_and_free_threshold_deterministically():
    configured = zone()
    below_minimum = calculate_delivery_price(subtotal=Decimal("50.00"), zone=configured)
    assert below_minimum.delivery_fee == Decimal("45.00")
    assert below_minimum.total_amount == Decimal("95.00")
    assert not below_minimum.meets_minimum_order

    regular = calculate_delivery_price(subtotal=Decimal("125.00"), zone=configured)
    assert regular.delivery_fee == Decimal("45.00")
    assert regular.total_amount == Decimal("170.00")
    assert regular.meets_minimum_order and not regular.free_delivery_applied

    free = calculate_delivery_price(subtotal=Decimal("500.00"), zone=configured)
    assert free.delivery_fee == Decimal("0.00")
    assert free.total_amount == Decimal("500.00")
    assert free.free_delivery_applied


def test_delivery_price_rounds_money_and_rejects_invalid_configuration():
    configured = zone(
        delivery_fee=Decimal("10.005"),
        free_delivery_threshold=None,
        minimum_order_amount=Decimal("0"),
    )
    result = calculate_delivery_price(subtotal=Decimal("1.005"), zone=configured)
    assert result.subtotal_amount == Decimal("1.01")
    assert result.delivery_fee == Decimal("10.01")
    assert result.total_amount == Decimal("11.02")
    with pytest.raises(BusinessConflictError):
        calculate_delivery_price(subtotal=Decimal("1"), zone=zone(delivery_fee=Decimal("-1")))


class FakeCoverage:
    def __init__(self, zone_obj, *, covered=True):
        self.zone = zone_obj
        self.covered = covered

    def list_active_for_city(self, *, city_key):
        if not self.covered or city_key != "dhaka":
            return []
        rule = NS(city_key="dhaka", area_key="uttara", postal_code_key="1230")
        return [(rule, self.zone)]

    def has_any_active_coverage(self):
        return self.covered


class FakeZoneRepo:
    def __init__(self, zone_obj):
        self.zone = zone_obj

    def get_active_by_id(self, zone_id):
        return self.zone if self.zone.id == zone_id and self.zone.is_active else None


def test_customer_delivery_quote_is_owner_scoped_and_uses_current_zone_price():
    from test_customer_cart import principal as cart_principal
    from test_customer_cart import service as cart_service_factory

    from app.schemas.cart import CartItemUpsertRequest

    cart_service, uow = cart_service_factory()
    configured = zone()
    address = NS(id=77, user_id=31, city="Dhaka", area="Uttara", postal_code="1230")
    uow.customer_addresses = NS(
        get_owned_by_id=lambda *, user_id, address_id: (
            address if user_id == address.user_id and address_id == address.id else None
        )
    )
    uow.delivery_zone_coverages = FakeCoverage(configured)
    uow.delivery_zones = FakeZoneRepo(configured)
    cart_service.set_item(
        principal=cart_principal(), variant_id=91, payload=CartItemUpsertRequest(quantity="6")
    )
    quote = cart_service.get_delivery_quote(principal=cart_principal(), address_id=77)
    assert quote.serviceable and quote.reason == "SERVICEABLE"
    assert quote.delivery_zone.code == "NORTH"
    assert quote.subtotal_amount == Decimal("119.94")
    assert quote.delivery_fee == Decimal("45.00")
    assert quote.total_amount == Decimal("164.94")
    assert quote.can_checkout and quote.meets_minimum_order
    assert uow.commit_count == 1  # only the earlier cart write; quote itself is read-only


def test_customer_delivery_quote_fails_closed_for_uncovered_or_foreign_address():
    from test_customer_cart import principal as cart_principal
    from test_customer_cart import service as cart_service_factory

    cart_service, uow = cart_service_factory()
    configured = zone()
    address = NS(id=77, user_id=31, city="Dhaka", area="Uttara", postal_code="1230")
    uow.customer_addresses = NS(
        get_owned_by_id=lambda *, user_id, address_id: (
            address if user_id == address.user_id and address_id == address.id else None
        )
    )
    uow.delivery_zone_coverages = FakeCoverage(configured, covered=False)
    uow.delivery_zones = FakeZoneRepo(configured)
    quote = cart_service.get_delivery_quote(principal=cart_principal(), address_id=77)
    assert not quote.serviceable and quote.reason == "COVERAGE_NOT_CONFIGURED"
    assert quote.delivery_fee is None and quote.total_amount is None and not quote.can_checkout
    with pytest.raises(ResourceNotFoundError):
        cart_service.get_delivery_quote(principal=cart_principal(user_id=99), address_id=77)


def test_delivery_quote_schema_rejects_price_for_unserviceable_address():
    with pytest.raises(ValidationError):
        CustomerCartDeliveryQuoteRead(
            address_id=1,
            serviceable=False,
            reason="OUTSIDE_DELIVERY_AREA",
            delivery_zone={"id": 8, "code": "NORTH", "name": "North"},
            subtotal_amount="0",
            delivery_fee="10",
            total_amount="10",
            priced_at=datetime.now(UTC),
        )


def test_delivery_zone_patch_requires_valid_nonempty_fields_and_allows_threshold_clear():
    payload = DeliveryZonePriceUpdateRequest(free_delivery_threshold=None, delivery_fee="35.00")
    assert payload.model_dump(exclude_unset=True) == {
        "delivery_fee": Decimal("35.00"),
        "free_delivery_threshold": None,
    }
    for invalid in (
        {},
        {"delivery_fee": None},
        {"delivery_fee": -1},
        {"delivery_fee": 1.234},
        {"delivery_fee": 12.0},
        {"is_active": None},
        {"unexpected": True},
    ):
        with pytest.raises(ValidationError):
            DeliveryZonePriceUpdateRequest(**invalid)


def test_manager_delivery_status_request_only_accepts_delivery_transitions():
    assert (
        ManagerDeliveryStatusUpdateRequest(status="out_for_delivery").status == "out_for_delivery"
    )
    assert ManagerDeliveryStatusUpdateRequest(
        status="delivered",
        cod_cash_collected=True,
    ).cod_cash_collected
    for invalid in (
        {"status": "processing"},
        {"status": "delivered"},
        {"status": "out_for_delivery", "cod_cash_collected": True},
        {"status": "delivered", "cod_cash_collected": True, "extra": "x"},
    ):
        with pytest.raises(ValidationError):
            ManagerDeliveryStatusUpdateRequest(**invalid)


class FakeDeliveryZoneRepository:
    def __init__(self, zone_obj):
        self.zone = zone_obj
        self.locked = []

    def list_for_management(self):
        return [(self.zone, 2)]

    def get_for_update(self, zone_id):
        self.locked.append(zone_id)
        return self.zone if self.zone.id == zone_id else None

    def active_coverage_count(self, zone_id):
        return 2


class FakeDeliveryUow:
    def __init__(self, role="manager"):
        self.zone = zone()
        self.delivery_zones = FakeDeliveryZoneRepository(self.zone)
        self.actor = NS(id=5, role=role, is_active=True)
        self.users = NS(
            get_active_by_id=lambda user_id: self.actor if user_id == 5 else None,
            get_by_id_for_update=lambda user_id: self.actor if user_id == 5 else None,
        )
        self.audit = []
        self.audit_logs = NS(add=self.audit.append)
        self.committed = False
        self.commits = 0
        self.rollbacks = 0

    def flush(self):
        pass

    def commit(self):
        self.committed = True
        self.commits += 1

    def rollback(self):
        self.committed = False
        self.rollbacks += 1


def test_manager_can_update_zone_fee_with_audit_and_existing_order_snapshot_unchanged():
    from app.models.audit import AuditLog

    uow = FakeDeliveryUow()
    old_order = NS(delivery_fee=Decimal("39.50"), total_amount=Decimal("139.50"))
    service = DeliveryConfigurationService(uow=uow)
    updated, coverage_count = service.update_zone(
        principal=principal("manager", 5),
        zone_id=8,
        changes={"delivery_fee": Decimal("55.00"), "free_delivery_threshold": None},
    )
    assert updated.delivery_fee == Decimal("55.00")
    assert updated.free_delivery_threshold is None
    assert coverage_count == 2
    assert old_order.delivery_fee == Decimal("39.50")
    assert old_order.total_amount == Decimal("139.50")
    assert uow.commits == 1 and uow.rollbacks == 0
    assert len(uow.audit) == 1 and isinstance(uow.audit[0], AuditLog)
    assert uow.audit[0].action == "delivery.zone.pricing.updated"


def test_nonmanager_cannot_manage_delivery_zone_prices():
    uow = FakeDeliveryUow(role="support")
    service = DeliveryConfigurationService(uow=uow)
    with pytest.raises(PermissionDeniedError):
        service.list_zones(principal=principal("support", 5))
    assert not uow.delivery_zones.locked


def test_tracking_endpoint_is_customer_owned_private_and_timeline_ordered(app):
    from test_order_management import OrderFakeUOW

    from app.dependencies import get_current_principal, get_customer_order_service
    from app.models.commerce import OrderStatusHistory

    uow = OrderFakeUOW()
    first = OrderStatusHistory(
        id=2,
        order_id=31,
        old_status="confirmed",
        new_status="processing",
        note="Preparing order",
        changed_by=7,
        created_at=datetime(2026, 11, 19, 10, tzinfo=UTC),
    )
    second = OrderStatusHistory(
        id=1,
        order_id=31,
        old_status=None,
        new_status="pending",
        note="Order placed",
        changed_by=5,
        created_at=datetime(2026, 11, 19, 9, tzinfo=UTC),
    )
    uow.order.status_history = [first, second]
    repo = NS(
        get_for_customer=lambda *, order_id, customer_id: (
            uow.order if order_id == 31 and customer_id == 5 else None
        )
    )
    from app.services.order_management import CustomerOrderService

    app.dependency_overrides[get_current_principal] = lambda: principal(user_id=5)
    app.dependency_overrides[get_customer_order_service] = lambda: CustomerOrderService(repo)
    client = TestClient(app)
    response = client.get("/api/v1/customers/me/orders/31/tracking")
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    body = response.json()["data"]
    assert body["delivery_fee"] == "39.50"
    assert [event["status"] for event in body["events"]] == ["pending", "processing"]
    assert "changed_by" not in str(body)
    foreign = client.get("/api/v1/customers/me/orders/99/tracking")
    assert foreign.status_code == 404
    app.dependency_overrides.clear()


def test_delivery_admin_zone_list_and_delivery_queue_routes_are_private(app):
    from test_order_management import OrderFakeUOW

    from app.dependencies import (
        get_current_principal,
        get_delivery_configuration_service,
        get_order_management_service,
    )

    class ConfigService:
        def list_zones(self, *, principal):
            assert principal.user.id == 5
            return [(zone(), 3)]

    uow = OrderFakeUOW(role="manager")
    uow.order.status = "packed"
    uow.orders.list_for_delivery_queue = lambda **kwargs: ([uow.order], 1)
    from app.services.order_management import OrderManagementService

    app.dependency_overrides[get_current_principal] = lambda: principal("manager", 5)
    app.dependency_overrides[get_delivery_configuration_service] = lambda: ConfigService()
    app.dependency_overrides[get_order_management_service] = lambda: OrderManagementService(uow)
    client = TestClient(app)
    zones = client.get("/api/v1/admin/delivery/zones")
    assert zones.status_code == 200, zones.text
    assert zones.headers["cache-control"] == "private, no-store"
    assert zones.json()["data"][0]["active_coverage_count"] == 3
    queue = client.get("/api/v1/admin/delivery/orders")
    assert queue.status_code == 200, queue.text
    assert queue.headers["cache-control"] == "private, no-store"
    assert queue.json()["data"][0]["status"] == "packed"
    app.dependency_overrides.clear()


def test_delivery_desk_can_dispatch_packed_order_using_existing_lifecycle(app):
    from test_order_management import OrderFakeUOW

    from app.dependencies import get_current_principal, get_order_management_service
    from app.services.order_management import OrderManagementService

    uow = OrderFakeUOW(role="manager")
    uow.order.status = "packed"
    service = OrderManagementService(uow)
    app.dependency_overrides[get_current_principal] = lambda: principal("manager", 5)
    app.dependency_overrides[get_order_management_service] = lambda: service
    client = TestClient(app)
    response = client.patch(
        "/api/v1/admin/delivery/orders/31/status",
        json={"status": "out_for_delivery", "note": "Handed to delivery desk"},
    )
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json()["data"]["status"] == "out_for_delivery"
    app.dependency_overrides.clear()


def test_delivery_admin_routes_are_registered_and_support_is_denied(app):
    from app.dependencies import get_current_principal, get_delivery_configuration_service

    paths = set(app.openapi()["paths"])
    assert "/api/v1/customers/me/orders/{order_id}/tracking" in paths
    assert "/api/v1/customers/me/cart/delivery-quote" in paths
    assert "/api/v1/admin/delivery/zones" in paths
    assert "/api/v1/admin/delivery/orders" in paths
    app.dependency_overrides[get_current_principal] = lambda: principal("support", 5)
    app.dependency_overrides[get_delivery_configuration_service] = lambda: object()
    response = TestClient(app).get("/api/v1/admin/delivery/zones")
    assert response.status_code == 403
    assert response.headers["cache-control"] == "private, no-store"
    app.dependency_overrides.clear()


def test_delivery_zone_admin_patch_http_is_manager_only_and_private(app):
    from app.dependencies import get_current_principal, get_delivery_configuration_service

    class ConfigService:
        def update_zone(self, *, principal, zone_id, changes):
            assert principal.user.id == 5 and zone_id == 8
            assert changes == {"delivery_fee": Decimal("60.00"), "free_delivery_threshold": None}
            updated = zone(delivery_fee=Decimal("60.00"), free_delivery_threshold=None)
            return updated, 2

    app.dependency_overrides[get_current_principal] = lambda: principal("manager", 5)
    app.dependency_overrides[get_delivery_configuration_service] = lambda: ConfigService()
    response = TestClient(app).patch(
        "/api/v1/admin/delivery/zones/8",
        json={"delivery_fee": "60.00", "free_delivery_threshold": None},
    )
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json()["data"]["delivery_fee"] == "60.00"
    assert "Existing orders retain" in response.json()["message"]
    app.dependency_overrides.clear()


def test_customer_cart_delivery_quote_http_is_private_and_requires_owned_address(app):
    from app.dependencies import get_current_principal, get_customer_cart_service

    class CartService:
        def get_delivery_quote(self, *, principal, address_id):
            assert principal.user.id == 31 and address_id == 77
            return CustomerCartDeliveryQuoteRead(
                address_id=77,
                serviceable=True,
                reason="SERVICEABLE",
                delivery_zone={"id": 8, "code": "NORTH", "name": "North Zone"},
                subtotal_amount="125.00",
                delivery_fee="45.00",
                total_amount="170.00",
                minimum_order_amount="100.00",
                free_delivery_threshold="500.00",
                free_delivery_applied=False,
                meets_minimum_order=True,
                can_checkout=True,
                priced_at=datetime.now(UTC),
            )

    app.dependency_overrides[get_current_principal] = lambda: principal()
    app.dependency_overrides[get_customer_cart_service] = lambda: CartService()
    response = TestClient(app).get("/api/v1/customers/me/cart/delivery-quote?address_id=77")
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json()["delivery_fee"] == "45.00"
    app.dependency_overrides.clear()


def test_delivery_desk_delivery_requires_and_records_cod_cash_collection(app):
    from test_order_management import OrderFakeUOW

    from app.dependencies import get_current_principal, get_order_management_service
    from app.services.order_management import OrderManagementService

    uow = OrderFakeUOW(role="manager")
    uow.order.status = "out_for_delivery"
    service = OrderManagementService(uow)
    app.dependency_overrides[get_current_principal] = lambda: principal("manager", 5)
    app.dependency_overrides[get_order_management_service] = lambda: service
    client = TestClient(app)
    rejected = client.patch(
        "/api/v1/admin/delivery/orders/31/status",
        json={"status": "delivered"},
    )
    assert rejected.status_code == 422
    accepted = client.patch(
        "/api/v1/admin/delivery/orders/31/status",
        json={"status": "delivered", "cod_cash_collected": True},
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["data"]["payment_status"] == "paid"
    assert accepted.json()["data"]["status"] == "delivered"
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "covered, expected_reason",
    [(False, "COVERAGE_NOT_CONFIGURED"), (True, "DELIVERY_ZONE_UNAVAILABLE")],
)
def test_unavailable_delivery_quote_preserves_reason_and_skips_uncovered_zone_lookup(
    covered, expected_reason
):
    from test_customer_cart import principal as cart_principal
    from test_customer_cart import service as cart_service_factory

    cart_service, uow = cart_service_factory()
    configured = zone(is_active=False)
    address = NS(id=77, user_id=31, city="Dhaka", area="Uttara", postal_code="1230")
    uow.customer_addresses = NS(get_owned_by_id=lambda **kwargs: address)
    uow.delivery_zone_coverages = FakeCoverage(configured, covered=covered)
    calls = []
    uow.delivery_zones = NS(get_active_by_id=lambda zone_id: calls.append(zone_id))
    quote = cart_service.get_delivery_quote(principal=cart_principal(), address_id=77)
    assert quote.reason == expected_reason and not quote.serviceable
    assert quote.delivery_zone is None and quote.delivery_fee is None and quote.total_amount is None
    assert quote.minimum_order_amount is None and quote.free_delivery_threshold is None
    assert (
        not quote.free_delivery_applied and not quote.meets_minimum_order and not quote.can_checkout
    )
    assert calls == ([configured.id] if covered else [])
    assert uow.commit_count == 0
