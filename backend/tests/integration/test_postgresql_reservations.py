"""Opt-in physical database acceptance, rolled back at the outer transaction.

Requires TEST_DATABASE_URL set to a *disposable* PostgreSQL database migrated to
revision 0012. No rows persist. This is not a substitute for two-connection
serialization/race stress tests or end-to-end checkout acceptance.
"""

from __future__ import annotations

import os
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.models.catalog import Product, ProductVariant
from app.models.commerce import Order, OrderItem
from app.models.identity import User
from app.models.inventory import (
    InventoryBatch,
    InventoryMovement,
    InventoryReservation,
    OrderItemBatch,
)
from app.schemas.inventory_contracts import StockReceiptRequest, StockReservationCommand
from app.services.inventory_reservations import InventoryReservationService
from app.services.inventory_writes import InventoryWriteService

pytestmark = pytest.mark.integration


def test_postgres_fefo_reserve_consume_release_and_ledgers():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL must point to a disposable migrated PostgreSQL database.")
    engine = create_engine(url)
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
                session = Session(
                    bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False
                )
                try:
                    token = uuid4().hex[:17]
                    staff = User(
                        full_name="QA staff",
                        username=f"invres_s_{token}",
                        email=f"invres_s_{token}@example.invalid",
                        password_hash="test-only",
                        role="inventory",
                        is_active=True,
                    )
                    customer = User(
                        full_name="QA customer",
                        username=f"invres_c_{token}",
                        email=f"invres_c_{token}@example.invalid",
                        password_hash="test-only",
                        role="customer",
                        is_active=True,
                    )
                    product = Product(
                        name="QA Reservation Item",
                        slug=f"qa-reserve-{token}",
                        requires_expiry_tracking=False,
                        is_active=True,
                    )
                    session.add_all([staff, customer, product])
                    session.flush()
                    variant = ProductVariant(
                        product_id=product.id,
                        variant_name="Test piece",
                        sku=f"QA-R-{token}",
                        unit_code="piece",
                        price=Decimal("2"),
                        is_active=True,
                        allow_fractional_quantity=False,
                    )
                    session.add(variant)
                    session.flush()
                    uow = SqlAlchemyUnitOfWork(session)
                    receiving = InventoryWriteService(uow)
                    who = SimpleNamespace(user=SimpleNamespace(id=staff.id))
                    today = session.scalar(select(func.current_date()))
                    # Later lot created first: earliest expiry must win, not first PK.
                    later = receiving.receive(
                        principal=who,
                        variant_id=variant.id,
                        payload=StockReceiptRequest(
                            quantity="5", expiry_date=today + timedelta(days=30)
                        ),
                        idempotency_key="qa-resv-receipt-later-0001",
                    )
                    earlier = receiving.receive(
                        principal=who,
                        variant_id=variant.id,
                        payload=StockReceiptRequest(
                            quantity="3", expiry_date=today + timedelta(days=10)
                        ),
                        idempotency_key="qa-resv-receipt-first-0001",
                    )
                    order = Order(
                        order_number=f"QA-R-{token}",
                        customer_id=customer.id,
                        recipient_name_snapshot="QA Recipient",
                        recipient_phone_snapshot="01700000000",
                        address_line1_snapshot="QA road",
                        city_snapshot="Dhaka",
                        subtotal_amount=Decimal("8"),
                        discount_amount=Decimal("0"),
                        delivery_fee=Decimal("0"),
                        total_amount=Decimal("8"),
                        status="pending",
                    )
                    session.add(order)
                    session.flush()
                    item = OrderItem(
                        order_id=order.id,
                        product_id=product.id,
                        variant_id=variant.id,
                        product_name_snapshot="QA Reservation Item",
                        unit_code_snapshot="piece",
                        quantity=Decimal("4"),
                        unit_price=Decimal("2"),
                        line_total=Decimal("8"),
                    )
                    session.add(item)
                    session.flush()
                    expiry = session.scalar(select(func.now())) + timedelta(minutes=20)
                    svc = InventoryReservationService(uow)
                    original = svc.reserve(
                        StockReservationCommand(
                            order_item_id=item.id, quantity="4", expires_at=expiry
                        )
                    )
                    assert [(r.batch_id, r.reserved_quantity) for r in original.reservations] == [
                        (earlier.batch.id, Decimal("3")),
                        (later.batch.id, Decimal("1")),
                    ]
                    assert (
                        svc.reserve(
                            StockReservationCommand(
                                order_item_id=item.id, quantity="4", expires_at=expiry
                            )
                        ).changed
                        is False
                    )
                    assert session.get(InventoryBatch, earlier.batch.id).remaining_quantity == 3
                    uow.commit()

                    order.status = "confirmed"
                    consumed = svc.consume_order_item(item.id)
                    assert consumed.changed and len(consumed.movements) == 2
                    assert all(r.status == "consumed" for r in consumed.reservations)
                    assert session.get(InventoryBatch, earlier.batch.id).remaining_quantity == 0
                    assert session.get(InventoryBatch, later.batch.id).remaining_quantity == 4
                    assert not svc.consume_order_item(item.id).changed
                    assert (
                        session.scalar(
                            select(func.count())
                            .select_from(OrderItemBatch)
                            .where(OrderItemBatch.order_item_id == item.id)
                        )
                        == 2
                    )
                    assert (
                        session.scalar(
                            select(func.count())
                            .select_from(InventoryMovement)
                            .where(
                                InventoryMovement.order_item_id == item.id,
                                InventoryMovement.movement_type == "sale",
                            )
                        )
                        == 2
                    )
                    uow.commit()

                    # A second order demonstrates release leaves physical stock intact.
                    order2 = Order(
                        order_number=f"QA-T-{token}",
                        customer_id=customer.id,
                        recipient_name_snapshot="QA Recipient",
                        recipient_phone_snapshot="01700000000",
                        address_line1_snapshot="QA road",
                        city_snapshot="Dhaka",
                        subtotal_amount=Decimal("2"),
                        discount_amount=Decimal("0"),
                        delivery_fee=Decimal("0"),
                        total_amount=Decimal("2"),
                        status="pending",
                    )
                    session.add(order2)
                    session.flush()
                    item2 = OrderItem(
                        order_id=order2.id,
                        product_id=product.id,
                        variant_id=variant.id,
                        product_name_snapshot="QA Reservation Item",
                        unit_code_snapshot="piece",
                        quantity=Decimal("1"),
                        unit_price=Decimal("2"),
                        line_total=Decimal("2"),
                    )
                    session.add(item2)
                    session.flush()
                    second = svc.reserve(
                        StockReservationCommand(
                            order_item_id=item2.id, quantity="1", expires_at=expiry
                        )
                    )
                    assert second.changed
                    assert svc.release_order_item(item2.id).changed
                    assert not svc.release_order_item(item2.id).changed
                    assert (
                        session.scalar(
                            select(func.count())
                            .select_from(InventoryReservation)
                            .where(
                                InventoryReservation.order_item_id == item2.id,
                                InventoryReservation.status == "released",
                            )
                        )
                        == 1
                    )
                    assert session.get(InventoryBatch, later.batch.id).remaining_quantity == 4
                    uow.commit()
                finally:
                    session.close()
            finally:
                outer.rollback()
    finally:
        engine.dispose()
