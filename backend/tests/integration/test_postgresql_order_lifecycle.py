"""Opt-in PostgreSQL acceptance for COD order lifecycle and FEFO inventory writes.

Requires TEST_DATABASE_URL pointing to a disposable database migrated through
revision 0012. Every fixture row is inside an outer transaction rolled back at
completion. This checks real row-locking/constraints on one connection; it is
not a two-connection concurrency stress test.
"""

from __future__ import annotations

import importlib.util
import os
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.orm import Session

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.models.catalog import Product, ProductVariant
from app.models.commerce import (
    Cart,
    CartItem,
    Order,
    OrderItem,
    OrderStatusHistory,
    PaymentTransaction,
)
from app.models.delivery import CustomerAddress, DeliveryZone, DeliveryZoneCoverage
from app.models.identity import User
from app.models.inventory import (
    InventoryBatch,
    InventoryMovement,
    InventoryReservation,
    OrderItemBatch,
)
from app.schemas.orders import CODCheckoutRequest
from app.services.checkout import CODCheckoutService
from app.services.order_management import OrderManagementService

pytestmark = pytest.mark.integration


def test_postgresql_cod_order_confirm_cancel_expiry_and_delivery_lifecycle():
    url = os.getenv("TEST_DATABASE_URL")
    if not url or importlib.util.find_spec("psycopg") is None:
        pytest.skip("Needs disposable TEST_DATABASE_URL, PostgreSQL driver and migration 0012.")
    engine = create_engine(url, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            assert conn.dialect.name == "postgresql"
            assert (
                conn.scalar(text("SELECT version_num FROM alembic_version"))
                == "0012_customer_ai_conversations"
            )
            conn.rollback()
            outer = conn.begin()
            try:
                with Session(
                    bind=conn,
                    join_transaction_mode="create_savepoint",
                    expire_on_commit=False,
                    autoflush=False,
                ) as session:
                    suffix = uuid4().hex[:12]
                    customer = User(
                        full_name="MVP QA Customer",
                        username=f"mvp4c_{suffix}",
                        email=f"mvp4c_{suffix}@example.invalid",
                        password_hash="test-only",
                        role="customer",
                        is_active=True,
                    )
                    manager = User(
                        full_name="MVP QA Manager",
                        username=f"mvp4m_{suffix}",
                        email=f"mvp4m_{suffix}@example.invalid",
                        password_hash="test-only",
                        role="manager",
                        is_active=True,
                    )
                    product = Product(
                        name="MVP QA Rice", slug=f"mvp4-rice-{suffix}", is_active=True
                    )
                    zone = DeliveryZone(
                        name="MVP QA Zone",
                        code=f"mvp4-{suffix}",
                        delivery_fee=Decimal("20.00"),
                        minimum_order_amount=Decimal("0.00"),
                        is_active=True,
                    )
                    session.add_all([customer, manager, product, zone])
                    session.flush()
                    session.add(
                        DeliveryZoneCoverage(
                            delivery_zone_id=zone.id,
                            city_key="dhaka",
                            is_active=True,
                        )
                    )
                    address = CustomerAddress(
                        user_id=customer.id,
                        recipient_name="MVP QA Customer",
                        phone="01700000000",
                        address_line1="QA Road",
                        city="Dhaka",
                        is_default=True,
                    )
                    variant = ProductVariant(
                        product_id=product.id,
                        sku=f"MVP4-{suffix}",
                        variant_name="1 kg",
                        unit_code="kg",
                        price=Decimal("50.00"),
                        is_active=True,
                        allow_fractional_quantity=False,
                    )
                    session.add_all([address, variant])
                    session.flush()
                    batch = InventoryBatch(
                        variant_id=variant.id,
                        received_quantity=Decimal("20"),
                        remaining_quantity=Decimal("20"),
                        status="available",
                        expiry_date=session.scalar(select(func.current_date()))
                        + timedelta(days=60),
                    )
                    session.add(batch)
                    session.flush()

                    customer_principal = type(
                        "Principal",
                        (),
                        {
                            "user": type(
                                "UserPrincipal", (), {"id": customer.id, "role": "customer"}
                            )()
                        },
                    )()
                    manager_principal = type(
                        "Principal",
                        (),
                        {
                            "user": type(
                                "UserPrincipal", (), {"id": manager.id, "role": "manager"}
                            )()
                        },
                    )()

                    def place(quantity: str, key: str):
                        cart = Cart(user_id=customer.id, status="active")
                        session.add(cart)
                        session.flush()
                        session.add(
                            CartItem(
                                cart_id=cart.id,
                                variant_id=variant.id,
                                quantity=Decimal(quantity),
                            )
                        )
                        session.flush()
                        uow = SqlAlchemyUnitOfWork(session)
                        result = CODCheckoutService(uow).place_order(
                            principal=customer_principal,
                            payload=CODCheckoutRequest(address_id=address.id),
                            idempotency_key=key,
                        )
                        return result.order_id

                    # Confirm consumes FEFO holds and records one sale movement.
                    first_id = place("2", f"mvp4-confirm-{suffix}-001")
                    uow = SqlAlchemyUnitOfWork(session)
                    orders = OrderManagementService(uow)
                    confirmed = orders.transition_manager_order(
                        principal=manager_principal,
                        order_id=first_id,
                        target_status="confirmed",
                    )
                    assert confirmed.order.status == "confirmed"
                    assert session.scalar(
                        select(func.sum(InventoryBatch.remaining_quantity)).where(
                            InventoryBatch.id == batch.id
                        )
                    ) == Decimal("18.000")
                    assert (
                        session.scalar(
                            select(func.count())
                            .select_from(InventoryMovement)
                            .where(
                                InventoryMovement.order_id == first_id,
                                InventoryMovement.movement_type == "sale",
                            )
                        )
                        == 1
                    )
                    assert (
                        session.scalar(
                            select(func.count())
                            .select_from(OrderItemBatch)
                            .join(
                                OrderItem,
                                OrderItem.id == OrderItemBatch.order_item_id,
                            )
                            .where(OrderItem.order_id == first_id)
                        )
                        == 1
                    )
                    for target in ("processing", "packed", "out_for_delivery"):
                        orders.transition_manager_order(
                            principal=manager_principal,
                            order_id=first_id,
                            target_status=target,
                        )
                    delivered = orders.transition_manager_order(
                        principal=manager_principal,
                        order_id=first_id,
                        target_status="delivered",
                        cod_cash_collected=True,
                    )
                    assert delivered.order.payment_status == "paid"
                    assert delivered.order.paid_amount == delivered.order.total_amount
                    assert (
                        session.scalar(
                            select(func.count())
                            .select_from(PaymentTransaction)
                            .where(
                                PaymentTransaction.order_id == first_id,
                                PaymentTransaction.gateway == "cash_on_delivery",
                            )
                        )
                        == 1
                    )
                    assert (
                        session.scalar(
                            select(func.count())
                            .select_from(OrderStatusHistory)
                            .where(OrderStatusHistory.order_id == first_id)
                        )
                        == 6
                    )

                    # Customer cancellation releases holds but never adds stock back,
                    # because pending checkout reservations did not deduct physical stock.
                    second_id = place("3", f"mvp4-cancel-{suffix}-002")
                    before_cancel = session.get(InventoryBatch, batch.id).remaining_quantity
                    cancelled = OrderManagementService(
                        SqlAlchemyUnitOfWork(session)
                    ).cancel_customer_order(
                        principal=customer_principal,
                        order_id=second_id,
                    )
                    assert cancelled.order.status == "cancelled"
                    assert session.get(InventoryBatch, batch.id).remaining_quantity == before_cancel
                    second_order = session.scalar(select(Order).where(Order.id == second_id))
                    for item in second_order.items:
                        rows = list(
                            session.scalars(
                                select(InventoryReservation).where(
                                    InventoryReservation.order_item_id == item.id
                                )
                            ).all()
                        )
                        assert rows and all(row.status == "released" for row in rows)

                    # A stale pending order is expired as a whole and cancelled.
                    third_id = place("1", f"mvp4-expire-{suffix}-003")
                    third_order = session.scalar(select(Order).where(Order.id == third_id))
                    item_ids = [item.id for item in third_order.items]
                    now = session.scalar(select(func.now()))
                    session.execute(
                        update(Order)
                        .where(Order.id == third_id)
                        .values(
                            created_at=now - timedelta(hours=25),
                        )
                    )
                    session.execute(
                        update(InventoryReservation)
                        .where(InventoryReservation.order_item_id.in_(item_ids))
                        .values(expires_at=now - timedelta(seconds=1))
                    )
                    session.flush()
                    expiry_result = OrderManagementService(
                        SqlAlchemyUnitOfWork(session)
                    ).expire_due_pending_orders(limit=10)
                    assert expiry_result.expired_orders == 1
                    assert (
                        session.scalar(select(Order.status).where(Order.id == third_id))
                        == "cancelled"
                    )
                    assert (
                        session.scalar(
                            select(func.count())
                            .select_from(InventoryReservation)
                            .where(
                                InventoryReservation.order_item_id.in_(item_ids),
                                InventoryReservation.status == "expired",
                            )
                        )
                        >= 1
                    )

                    # Manager status and customer reads remain tied to the actual order owner.
                    customer_orders = SqlAlchemyUnitOfWork(session).orders
                    assert (
                        customer_orders.get_for_customer(order_id=first_id, customer_id=customer.id)
                        is not None
                    )
                    assert (
                        customer_orders.get_for_customer(order_id=first_id, customer_id=manager.id)
                        is None
                    )
            finally:
                outer.rollback()
    finally:
        engine.dispose()
