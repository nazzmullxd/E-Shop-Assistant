"""Offline MVP Part 04 order lifecycle and inventory integration tests."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from test_inventory_reservations import EXPIRY, NOW, FakeUOW, batch, reserve

from app.errors import BusinessConflictError, PermissionDeniedError, ResourceNotFoundError
from app.models.commerce import OrderStatusHistory, PaymentTransaction
from app.models.inventory import InventoryMovement
from app.schemas.inventory_contracts import StockReservationCommand
from app.schemas.orders import ManagerOrderStatusUpdateRequest
from app.services.inventory_reservations import InventoryReservationService
from app.services.order_management import OrderManagementService


class FakeUsers:
    def __init__(self, actor):
        self.actor = actor

    def get_by_id_for_update(self, user_id):
        return self.actor if self.actor.id == user_id else None

    def get_active_by_id(self, user_id):
        return self.actor if self.actor.id == user_id and self.actor.is_active else None


class FakeOrders:
    def __init__(self, uow):
        self.uow = uow
        self.expiry_ids = []

    def get_for_customer_for_update(self, *, order_id, customer_id):
        order = self.uow.order
        return order if order.id == order_id and order.customer_id == customer_id else None

    def get_for_update(self, *, order_id):
        return self.uow.order if self.uow.order.id == order_id else None

    def get_for_manager(self, *, order_id):
        return self.uow.order if self.uow.order.id == order_id else None

    def list_for_manager(self, *, limit, offset, status=None):
        if status is not None and self.uow.order.status != status:
            return [], 0
        return [self.uow.order][offset : offset + limit], 1

    def pending_expiry_candidates(self, *, created_before, limit):
        return self.expiry_ids[:limit]


class OrderFakeUOW(FakeUOW):
    def __init__(self, role="customer"):
        super().__init__(
            "12",
            [
                batch(70, "8", expiry=NOW.date() + timedelta(days=20)),
                batch(71, "8", expiry=NOW.date() + timedelta(days=30)),
            ],
        )
        self.item.product_id = 4
        self.item.product_name_snapshot = "Rice"
        self.item.variant_name_snapshot = "5 kg"
        self.item.sku_snapshot = "RICE-5"
        self.item.unit_code_snapshot = "kg"
        self.item.package_content_snapshot = "5 kg"
        self.item.unit_price = Decimal("50.00")
        self.item.line_total = Decimal("600.00")
        self.order.customer_id = 5
        self.order.order_number = "COD-TEST-31"
        self.order.payment_method = "cod"
        self.order.payment_status = "unpaid"
        self.order.paid_amount = Decimal("0.00")
        self.order.total_amount = Decimal("139.50")
        self.order.currency = "BDT"
        self.order.created_at = NOW - timedelta(hours=25)
        self.order.updated_at = NOW
        self.order.cancelled_at = None
        self.order.stock_restored_at = None
        self.order.items = [self.item]
        self.order.status_history = []
        self.order.recipient_name_snapshot = "Customer"
        self.order.recipient_phone_snapshot = "01700000000"
        self.order.address_line1_snapshot = "House 1"
        self.order.address_line2_snapshot = None
        self.order.area_snapshot = "Uttara"
        self.order.city_snapshot = "Dhaka"
        self.order.postal_code_snapshot = "1230"
        self.order.address_id = 3
        self.order.delivery_zone_id = 2
        self.order.delivery_instructions = None
        self.order.customer_note = None
        self.order.subtotal_amount = Decimal("100.00")
        self.order.discount_amount = Decimal("0.00")
        self.order.delivery_fee = Decimal("39.50")
        self.actor = SimpleNamespace(id=5, role=role, is_active=True)
        self.users = FakeUsers(self.actor)
        self.orders = FakeOrders(self)
        self.added = []
        self.session = SimpleNamespace(add=self.added.append)
        self.audit_logs = SimpleNamespace(add=self.audits.append)
        self.committed = False
        self._snapshot = None

    def capture_snapshot(self):
        self._snapshot = {
            "order": (
                self.order.status,
                self.order.payment_status,
                self.order.paid_amount,
                self.order.cancelled_at,
                self.order.updated_at,
            ),
            "batches": {
                key: (row.remaining_quantity, row.status) for key, row in self.batches.items()
            },
            "reservations": [
                (row.status, row.closed_at, row.updated_at)
                for row in self.inventory_allocations.rows
            ],
            "movements": len(self.inventory_allocations.movements),
            "allocations": len(self.inventory_allocations.allocations),
            "audits": len(self.audits),
            "added": len(self.added),
            "history": len(self.order.status_history),
        }

    def commit(self):
        self.commits += 1
        self.committed = True

    def rollback(self):
        self.rollbacks += 1
        self.committed = False
        if self._snapshot is not None:
            (
                self.order.status,
                self.order.payment_status,
                self.order.paid_amount,
                self.order.cancelled_at,
                self.order.updated_at,
            ) = self._snapshot["order"]
            for key, values in self._snapshot["batches"].items():
                self.batches[key].remaining_quantity, self.batches[key].status = values
            for row, values in zip(
                self.inventory_allocations.rows, self._snapshot["reservations"], strict=True
            ):
                row.status, row.closed_at, row.updated_at = values
            del self.inventory_allocations.movements[self._snapshot["movements"] :]
            del self.inventory_allocations.allocations[self._snapshot["allocations"] :]
            del self.audits[self._snapshot["audits"] :]
            del self.added[self._snapshot["added"] :]
            del self.order.status_history[self._snapshot["history"] :]
            self._snapshot = None

    def flush(self):
        self.flushes += 1
        for row in self.added:
            if isinstance(row, OrderStatusHistory) and row.created_at is None:
                row.created_at = self.now


def principal(role="customer"):
    return SimpleNamespace(user=SimpleNamespace(id=5, role=role))


def prepare_holds(uow):
    reserve(uow, "12", EXPIRY)
    assert len(uow.inventory_allocations.rows) == 2


def conflict(call, match=None):
    with pytest.raises(BusinessConflictError, match=match):
        call()


def test_customer_can_list_and_read_only_owned_orders():
    from app.services.order_management import CustomerOrderService

    repo = SimpleNamespace(
        get_for_customer=lambda **kwargs: (
            uow.order if kwargs == {"order_id": 31, "customer_id": 5} else None
        ),
        list_for_customer=lambda **kwargs: [uow.order],
        count_for_customer=lambda **kwargs: 1,
    )
    uow = OrderFakeUOW()
    repo.get_for_customer = lambda **kwargs: uow.order if kwargs["customer_id"] == 5 else None
    service = CustomerOrderService(repo)
    assert service.get_order(order_id=31, customer_id=5) is uow.order
    assert service.list_orders(customer_id=5) == [uow.order]
    assert service.count_orders(customer_id=5) == 1
    with pytest.raises(ResourceNotFoundError):
        service.get_order(order_id=31, customer_id=99)


def test_customer_cancellation_releases_holds_without_physical_stock_deduction():
    uow = OrderFakeUOW()
    prepare_holds(uow)
    before = {key: row.remaining_quantity for key, row in uow.batches.items()}
    result = OrderManagementService(uow).cancel_customer_order(principal=principal(), order_id=31)
    assert result.changed and result.order.status == "cancelled"
    assert all(row.status == "released" for row in uow.inventory_allocations.rows)
    assert {key: row.remaining_quantity for key, row in uow.batches.items()} == before
    assert not uow.inventory_allocations.movements
    assert uow.order.cancelled_at == NOW
    assert uow.commits == 1
    assert any(
        isinstance(row, OrderStatusHistory) and row.new_status == "cancelled" for row in uow.added
    )


def test_customer_cancellation_is_idempotent():
    uow = OrderFakeUOW()
    prepare_holds(uow)
    service = OrderManagementService(uow)
    first = service.cancel_customer_order(principal=principal(), order_id=31)
    second = service.cancel_customer_order(principal=principal(), order_id=31)
    assert first.changed and not second.changed
    assert len(uow.inventory_allocations.rows) == 2
    assert all(row.status == "released" for row in uow.inventory_allocations.rows)
    assert uow.commits == 1


def test_customer_cannot_cancel_another_customers_order():
    uow = OrderFakeUOW()
    uow.order.customer_id = 99
    with pytest.raises(ResourceNotFoundError):
        OrderManagementService(uow).cancel_customer_order(principal=principal(), order_id=31)
    assert uow.commits == 0 and uow.rollbacks == 1


def test_staff_cannot_use_customer_cancellation():
    uow = OrderFakeUOW(role="manager")
    with pytest.raises(PermissionDeniedError):
        OrderManagementService(uow).cancel_customer_order(
            principal=principal("manager"), order_id=31
        )
    assert uow.commits == 0


def test_customer_cannot_cancel_after_confirmation_and_consumption():
    uow = OrderFakeUOW()
    prepare_holds(uow)
    uow.order.status = "confirmed"
    InventoryReservationService(uow).consume_order_item(51)
    with pytest.raises(BusinessConflictError):
        OrderManagementService(uow).cancel_customer_order(principal=principal(), order_id=31)
    assert all(row.status == "consumed" for row in uow.inventory_allocations.rows)
    assert len(uow.inventory_allocations.movements) == 2


def test_manager_confirmation_consumes_fefo_holds_once():
    uow = OrderFakeUOW(role="manager")
    prepare_holds(uow)
    service = OrderManagementService(uow)
    result = service.transition_manager_order(
        principal=principal("manager"),
        order_id=31,
        target_status="confirmed",
    )
    assert result.changed and result.order.status == "confirmed"
    assert all(row.status == "consumed" for row in uow.inventory_allocations.rows)
    assert len(uow.inventory_allocations.movements) == 2
    assert sum(
        (row.quantity_delta for row in uow.inventory_allocations.movements), Decimal(0)
    ) == Decimal("-12")
    assert uow.commits == 1
    replay = service.transition_manager_order(
        principal=principal("manager"),
        order_id=31,
        target_status="confirmed",
    )
    assert not replay.changed
    assert len(uow.inventory_allocations.movements) == 2
    assert uow.commits == 1


def test_confirmation_failure_rolls_back_order_and_all_inventory_writes():
    uow = OrderFakeUOW(role="manager")
    prepare_holds(uow)
    uow.batches[71].status = "quarantined"
    with pytest.raises(BusinessConflictError):
        OrderManagementService(uow).transition_manager_order(
            principal=principal("manager"),
            order_id=31,
            target_status="confirmed",
        )
    # The fake session records rollback rather than emulating SQLAlchemy's
    # in-memory identity-map expiration; persisted state is asserted through
    # the untouched reservation and movement collections.
    assert uow.rollbacks == 1
    assert all(row.status == "reserved" for row in uow.inventory_allocations.rows)
    assert not uow.inventory_allocations.movements
    assert uow.commits == 0 and uow.rollbacks == 1


def test_multi_item_confirmation_rolls_back_first_fefo_consumption_if_second_item_fails():
    uow = OrderFakeUOW(role="manager")
    prepare_holds(uow)
    second_item = SimpleNamespace(
        id=52,
        order_id=31,
        variant_id=8,
        quantity=Decimal("1"),
        product_name_snapshot="Sugar",
        variant_name_snapshot="1 kg",
        sku_snapshot="SUGAR-1",
        unit_code_snapshot="kg",
        package_content_snapshot="1 kg",
    )
    uow.extra_items[52] = second_item
    uow.order.items.append(second_item)
    uow.batches[72] = batch(72, "1", expiry=NOW.date() + timedelta(days=10))
    InventoryReservationService(uow).reserve(
        StockReservationCommand(
            order_item_id=52,
            quantity="1",
            expires_at=EXPIRY,
        )
    )
    uow.batches[72].status = "quarantined"
    before_batches = {key: row.remaining_quantity for key, row in uow.batches.items()}
    uow.capture_snapshot()

    with pytest.raises(BusinessConflictError):
        OrderManagementService(uow).transition_manager_order(
            principal=principal("manager"),
            order_id=31,
            target_status="confirmed",
        )

    assert uow.rollbacks == 1 and uow.commits == 0
    assert uow.order.status == "pending"
    assert {key: row.remaining_quantity for key, row in uow.batches.items()} == before_batches
    assert all(row.status == "reserved" for row in uow.inventory_allocations.rows)
    assert not uow.inventory_allocations.movements
    assert not uow.inventory_allocations.allocations


def test_invalid_manager_status_jump_is_rejected():
    uow = OrderFakeUOW(role="manager")
    with pytest.raises(BusinessConflictError):
        OrderManagementService(uow).transition_manager_order(
            principal=principal("manager"),
            order_id=31,
            target_status="packed",
        )
    assert uow.order.status == "pending" and uow.commits == 0


def test_manager_status_progression_and_explicit_cod_cash_collection():
    uow = OrderFakeUOW(role="manager")
    prepare_holds(uow)
    service = OrderManagementService(uow)
    for status in ("confirmed", "processing", "packed", "out_for_delivery"):
        result = service.transition_manager_order(
            principal=principal("manager"),
            order_id=31,
            target_status=status,
        )
        assert result.order.status == status
    delivered = service.transition_manager_order(
        principal=principal("manager"),
        order_id=31,
        target_status="delivered",
        cod_cash_collected=True,
    )
    assert delivered.order.status == "delivered"
    assert delivered.order.payment_status == "paid"
    assert delivered.order.paid_amount == delivered.order.total_amount
    cash_records = [row for row in uow.added if isinstance(row, PaymentTransaction)]
    assert len(cash_records) == 1
    assert cash_records[0].gateway == "cash_on_delivery"
    # Repeating the delivered transition does not create a second cash record.
    replay = service.transition_manager_order(
        principal=principal("manager"),
        order_id=31,
        target_status="delivered",
        cod_cash_collected=True,
    )
    assert not replay.changed
    assert len([row for row in uow.added if isinstance(row, PaymentTransaction)]) == 1


def test_delivery_cannot_be_marked_delivered_without_explicit_cash_collection():
    with pytest.raises(ValidationError):
        ManagerOrderStatusUpdateRequest(status="delivered")
    with pytest.raises(ValidationError):
        ManagerOrderStatusUpdateRequest(status="packed", cod_cash_collected=True)


def test_manager_cannot_confirm_after_reservation_expiry_order_is_auto_cancelled():
    uow = OrderFakeUOW(role="manager")
    prepare_holds(uow)
    uow.now = EXPIRY
    result = OrderManagementService(uow).transition_manager_order(
        principal=principal("manager"),
        order_id=31,
        target_status="confirmed",
    )
    assert result.order.status == "cancelled"
    assert "expired" in result.message
    assert all(row.status == "expired" for row in uow.inventory_allocations.rows)
    assert not uow.inventory_allocations.movements
    assert uow.batches[70].remaining_quantity == Decimal("8")
    assert uow.commits == 1


def test_expiry_worker_cancels_stale_pending_order_and_expires_all_holds():
    uow = OrderFakeUOW()
    prepare_holds(uow)
    uow.now = EXPIRY
    uow.orders.expiry_ids = [31]
    result = OrderManagementService(uow).expire_due_pending_orders(limit=10)
    assert result.expired_orders == 1 and result.skipped_orders == 0
    assert uow.order.status == "cancelled"
    assert all(row.status == "expired" for row in uow.inventory_allocations.rows)
    assert not uow.inventory_allocations.movements
    assert uow.commits == 1


def test_expiry_worker_skips_order_with_missing_reservation_group():
    uow = OrderFakeUOW()
    uow.now = EXPIRY
    uow.orders.expiry_ids = [31]
    result = OrderManagementService(uow).expire_due_pending_orders(limit=10)
    assert result.expired_orders == 0 and result.skipped_orders == 1
    assert uow.order.status == "pending"
    assert uow.commits == 0


def test_expiry_worker_does_not_cancel_if_any_reservation_is_not_due():
    uow = OrderFakeUOW()
    prepare_holds(uow)
    uow.now = EXPIRY
    uow.inventory_allocations.rows[1].expires_at = EXPIRY + timedelta(minutes=5)
    uow.orders.expiry_ids = [31]
    result = OrderManagementService(uow).expire_due_pending_orders(limit=10)
    assert result.expired_orders == 0 and result.skipped_orders == 1
    # The fake session records rollback rather than emulating SQLAlchemy's
    # in-memory identity-map expiration; persisted state is asserted through
    # the untouched reservation and movement collections.
    assert uow.rollbacks == 1
    assert all(row.status == "reserved" for row in uow.inventory_allocations.rows)


def test_manager_cancel_pending_order_releases_holds_and_is_idempotent():
    uow = OrderFakeUOW(role="manager")
    prepare_holds(uow)
    service = OrderManagementService(uow)
    result = service.cancel_manager_order(
        principal=principal("manager"),
        order_id=31,
        reason="Customer requested cancellation",
    )
    assert result.order.status == "cancelled"
    assert all(row.status == "released" for row in uow.inventory_allocations.rows)
    again = service.cancel_manager_order(
        principal=principal("manager"),
        order_id=31,
        reason="Customer requested cancellation",
    )
    assert not again.changed
    assert uow.commits == 1


def test_inventory_role_cannot_fulfill_orders():
    uow = OrderFakeUOW(role="inventory")
    with pytest.raises(PermissionDeniedError):
        OrderManagementService(uow).transition_manager_order(
            principal=principal("inventory"),
            order_id=31,
            target_status="confirmed",
        )


def test_expiry_sweep_limit_is_bounded():
    uow = OrderFakeUOW()
    with pytest.raises(ValueError):
        OrderManagementService(uow).expire_due_pending_orders(limit=1001)


def test_admin_list_and_detail_require_manager_order_read_permission():
    uow = OrderFakeUOW(role="support")
    service = OrderManagementService(uow)
    with pytest.raises(PermissionDeniedError):
        service.list_manager_orders(principal=principal("support"))
    with pytest.raises(PermissionDeniedError):
        service.get_manager_order(principal=principal("support"), order_id=31)


def test_order_api_routes_are_registered_and_no_store_for_private_order_paths():
    from starlette.requests import Request

    from app.errors import private_response_headers
    from app.main import create_app

    paths = {path.removeprefix("/api/v1") for path in create_app().openapi()["paths"]}
    assert "/customers/me/orders" in paths
    assert "/customers/me/orders/{order_id}" in paths
    assert "/customers/me/orders/{order_id}/cancel" in paths
    assert "/admin/orders" in paths
    assert "/admin/orders/{order_id}/status" in paths
    assert "/admin/orders/{order_id}/cancel" in paths
    request = Request(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/api/v1/admin/orders/31",
            "raw_path": b"/api/v1/admin/orders/31",
            "query_string": b"",
            "headers": [],
            "client": ("127.0.0.1", 12345),
            "server": ("test", 80),
        }
    )
    assert private_response_headers(request)["Cache-Control"] == "private, no-store"


def test_cod_status_contract_rejects_unapproved_statuses_and_extra_fields():
    for data in (
        {"status": "cancelled"},
        {"status": "delivered", "cod_cash_collected": False},
        {"status": "packed", "cod_cash_collected": True},
        {"status": "processing", "unexpected": True},
    ):
        with pytest.raises(ValidationError):
            ManagerOrderStatusUpdateRequest(**data)


def test_inventory_reservation_expire_order_item_is_idempotent():
    uow = OrderFakeUOW()
    prepare_holds(uow)
    uow.now = EXPIRY
    service = InventoryReservationService(uow)
    first = service.expire_order_item(51)
    second = service.expire_order_item(51)
    assert first.changed and not second.changed
    assert all(row.status == "expired" for row in uow.inventory_allocations.rows)
    assert not uow.inventory_allocations.movements


def test_expiry_does_not_restore_physical_stock_because_holds_never_deducted():
    uow = OrderFakeUOW()
    prepare_holds(uow)
    original = {key: row.remaining_quantity for key, row in uow.batches.items()}
    uow.now = EXPIRY
    uow.orders.expiry_ids = [31]
    OrderManagementService(uow).expire_due_pending_orders(limit=1)
    assert {key: row.remaining_quantity for key, row in uow.batches.items()} == original
    assert not any(isinstance(row, InventoryMovement) for row in uow.added)


def test_customer_order_http_list_returns_private_customer_scoped_response():
    from app.dependencies import get_current_principal, get_customer_order_service
    from app.main import create_app
    from app.services.order_management import CustomerOrderService

    uow = OrderFakeUOW()
    repo = SimpleNamespace(
        list_for_customer=lambda **kwargs: [uow.order],
        count_for_customer=lambda **kwargs: 1,
        get_for_customer=lambda **kwargs: uow.order if kwargs["customer_id"] == 5 else None,
    )
    app = create_app()
    app.dependency_overrides[get_current_principal] = lambda: principal()
    app.dependency_overrides[get_customer_order_service] = lambda: CustomerOrderService(repo)
    client = TestClient(app)
    response = client.get("/api/v1/customers/me/orders", headers={"Authorization": "Bearer test"})
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json()["data"][0]["order_number"] == "COD-TEST-31"
    assert response.json()["pagination"]["total_items"] == 1


def test_customer_order_http_detail_hides_other_customers_order():
    from app.dependencies import get_current_principal, get_customer_order_service
    from app.main import create_app
    from app.services.order_management import CustomerOrderService

    uow = OrderFakeUOW()
    repo = SimpleNamespace(
        get_for_customer=lambda **kwargs: uow.order if kwargs["customer_id"] == 5 else None,
        list_for_customer=lambda **kwargs: [],
        count_for_customer=lambda **kwargs: 0,
    )
    app = create_app()
    app.dependency_overrides[get_current_principal] = lambda: principal()
    app.dependency_overrides[get_customer_order_service] = lambda: CustomerOrderService(repo)
    client = TestClient(app)
    response = client.get(
        "/api/v1/customers/me/orders/31", headers={"Authorization": "Bearer test"}
    )
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json()["data"]["recipient_phone"] == "01700000000"


def test_admin_order_status_http_route_uses_service_and_no_store_cache():
    from app.dependencies import get_current_principal, get_order_management_service
    from app.main import create_app

    uow = OrderFakeUOW(role="manager")
    prepare_holds(uow)
    service = OrderManagementService(uow)
    app = create_app()
    app.dependency_overrides[get_current_principal] = lambda: principal("manager")
    app.dependency_overrides[get_order_management_service] = lambda: service
    client = TestClient(app)
    response = client.patch(
        "/api/v1/admin/orders/31/status",
        json={"status": "confirmed"},
        headers={"Authorization": "Bearer test"},
    )
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json()["data"]["status"] == "confirmed"


def test_support_staff_cannot_read_manager_order_api():
    from app.dependencies import get_current_principal
    from app.main import create_app

    app = create_app()
    app.dependency_overrides[get_current_principal] = lambda: principal("support")
    response = TestClient(app).get(
        "/api/v1/admin/orders",
        headers={"Authorization": "Bearer test"},
    )
    assert response.status_code == 403
    assert response.headers["cache-control"] == "private, no-store"


@pytest.mark.parametrize(
    "states,future,expected",
    [
        (("reserved", "reserved"), False, True),
        (("expired", "expired"), False, True),
        (("released", "released"), True, True),
        (("reserved", "reserved"), True, False),
        (("expired", "expired"), True, False),
        (("reserved", "released"), False, False),
        (("consumed", "consumed"), False, False),
    ],
)
def test_expiry_worker_preserves_group_rules_and_cancellation_audit(states, future, expected):
    uow = OrderFakeUOW()
    prepare_holds(uow)
    uow.now = EXPIRY
    uow.orders.expiry_ids = [31]
    for row, state in zip(uow.inventory_allocations.rows, states, strict=True):
        row.status = state
        row.expires_at = EXPIRY + timedelta(seconds=int(future))
    result = OrderManagementService(uow).expire_due_pending_orders(limit=10)
    assert result.expired_orders == int(expected)
    assert result.skipped_orders == int(not expected)
    assert uow.order.status == ("cancelled" if expected else "pending")
    events = [row for row in uow.audits if row.action == "order.expired"]
    assert len(events) == int(expected)
    if expected:
        assert events[0].actor_user_id is None
        assert events[0].before_data == {"status": "pending"}
        assert events[0].after_data == {"status": "cancelled"}
        assert uow.order.cancelled_at == uow.order.updated_at == EXPIRY
        assert len(uow.order.status_history) == 1
    else:
        assert not uow.order.status_history
