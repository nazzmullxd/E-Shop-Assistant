"""Opt-in Phase 9 milestone PostgreSQL acceptance; requires disposable migrated DB.

All test records stay inside an outer transaction that is rolled back. Never
point TEST_DATABASE_URL at production. This is a single-connection physical DB
check; two-connection races remain a separate release gate.
"""

from __future__ import annotations

import os
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.orm import Session

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.errors import BusinessConflictError
from app.models.catalog import Product, ProductVariant
from app.models.commerce import Order, OrderItem
from app.models.identity import User
from app.models.inventory import (
    InventoryBatch,
    InventoryMovement,
    InventoryReservation,
    OrderItemBatch,
)
from app.repositories.inventory_reporting import InventoryReportingRepository
from app.schemas.inventory_contracts import (
    StockAdjustmentRequest,
    StockReceiptRequest,
    StockReservationCommand,
)
from app.services.inventory_reservations import InventoryReservationService
from app.services.inventory_writes import InventoryWriteService

pytestmark = pytest.mark.integration


def test_postgres_inventory_receipt_adjustment_reservation_expiry_and_diagnostics():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires a disposable PostgreSQL TEST_DATABASE_URL migrated to revision 0012.")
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
                with Session(
                    bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False
                ) as session:
                    token = uuid4().hex[:18]
                    staff = User(
                        full_name="QA inventory",
                        username=f"qa_m9_{token}",
                        email=f"qa_m9_{token}@example.invalid",
                        password_hash="qa-not-login",
                        role="inventory",
                        is_active=True,
                    )
                    customer = User(
                        full_name="QA buyer",
                        username=f"qa_m9c_{token}",
                        email=f"qa_m9c_{token}@example.invalid",
                        password_hash="qa-not-login",
                        role="customer",
                        is_active=True,
                    )
                    product = Product(
                        name="QA FEFO",
                        slug=f"qa-fefo-{token}",
                        requires_expiry_tracking=False,
                        is_active=True,
                    )
                    session.add_all([staff, customer, product])
                    session.flush()
                    variant = ProductVariant(
                        product_id=product.id,
                        variant_name="Each",
                        sku=f"QA-M9-{token}",
                        unit_code="piece",
                        price=Decimal("10"),
                        is_active=True,
                        allow_fractional_quantity=False,
                    )
                    session.add(variant)
                    session.flush()
                    uow = SqlAlchemyUnitOfWork(session)
                    principal = SimpleNamespace(user=SimpleNamespace(id=staff.id))
                    today = session.scalar(select(func.current_date()))
                    receiving = InventoryWriteService(uow)
                    later = receiving.receive(
                        principal=principal,
                        variant_id=variant.id,
                        payload=StockReceiptRequest(
                            quantity="6", expiry_date=today + timedelta(days=30)
                        ),
                        idempotency_key="qa-m9-later-0001",
                    )
                    earlier = receiving.receive(
                        principal=principal,
                        variant_id=variant.id,
                        payload=StockReceiptRequest(
                            quantity="4", expiry_date=today + timedelta(days=10)
                        ),
                        idempotency_key="qa-m9-earlier-0001",
                    )
                    # Staff correction must be visible in both physical stock and ledger.
                    damaged = InventoryWriteService(uow).adjust(
                        principal=principal,
                        batch_id=later.batch.id,
                        payload=StockAdjustmentRequest(
                            movement_type="damage", quantity="1", reason="QA damage"
                        ),
                        idempotency_key="qa-m9-damage-0001",
                    )
                    assert damaged.batch.remaining_quantity == Decimal("5")
                    order = Order(
                        order_number=f"QA-M9-{token}",
                        customer_id=customer.id,
                        recipient_name_snapshot="QA",
                        recipient_phone_snapshot="01700000000",
                        address_line1_snapshot="QA road",
                        city_snapshot="Dhaka",
                        subtotal_amount=Decimal("70"),
                        discount_amount=Decimal("0"),
                        delivery_fee=Decimal("0"),
                        total_amount=Decimal("70"),
                        status="pending",
                    )
                    session.add(order)
                    session.flush()
                    item = OrderItem(
                        order_id=order.id,
                        product_id=product.id,
                        variant_id=variant.id,
                        product_name_snapshot="QA FEFO",
                        unit_code_snapshot="piece",
                        quantity=Decimal("7"),
                        unit_price=Decimal("10"),
                        line_total=Decimal("70"),
                    )
                    session.add(item)
                    session.flush()
                    now = session.scalar(select(func.now()))
                    reservations = InventoryReservationService(uow)
                    allocated = reservations.reserve(
                        StockReservationCommand(
                            order_item_id=item.id,
                            quantity="7",
                            expires_at=now + timedelta(minutes=20),
                        )
                    )
                    assert [
                        (r.batch_id, Decimal(r.reserved_quantity)) for r in allocated.reservations
                    ] == [(earlier.batch.id, Decimal("4")), (later.batch.id, Decimal("3"))]
                    assert not reservations.reserve(
                        StockReservationCommand(
                            order_item_id=item.id,
                            quantity="7",
                            expires_at=now + timedelta(minutes=20),
                        )
                    ).changed
                    assert not session.scalars(
                        select(OrderItemBatch).where(OrderItemBatch.order_item_id == item.id)
                    ).all()
                    uow.commit()  # keep the reservation despite the deliberately failing adjustment
                    # Reservation cannot be overwritten by a conflicting correction.
                    with pytest.raises(BusinessConflictError):
                        InventoryWriteService(uow).adjust(
                            principal=principal,
                            batch_id=earlier.batch.id,
                            payload=StockAdjustmentRequest(
                                movement_type="damage", quantity="2", reason="QA hold"
                            ),
                            idempotency_key="qa-m9-blocked-0001",
                        )
                    session.expire_all()
                    assert session.get(
                        InventoryBatch, earlier.batch.id
                    ).remaining_quantity == Decimal("4")
                    # No physical decrement on reservation; no negative availability.
                    reporting = InventoryReportingRepository(session)
                    availability = reporting.availability(variant.id)
                    assert Decimal(availability.available_quantity) == Decimal("2")
                    # A successful expiry sweeps the WHOLE item atomically and frees all holds.
                    due_at = now - timedelta(seconds=10)
                    session.execute(
                        update(InventoryReservation)
                        .where(InventoryReservation.order_item_id == item.id)
                        .values(expires_at=due_at)
                    )
                    session.flush()
                    assert reservations.expire_due(limit=1) == 2
                    assert reservations.expire_due(limit=1) == 0
                    assert set(
                        session.scalars(
                            select(InventoryReservation.status).where(
                                InventoryReservation.order_item_id == item.id
                            )
                        ).all()
                    ) == {"expired"}
                    assert not session.scalars(
                        select(InventoryMovement).where(InventoryMovement.order_item_id == item.id)
                    ).all()
                    assert not session.scalars(
                        select(OrderItemBatch).where(OrderItemBatch.order_item_id == item.id)
                    ).all()
                    session.expire_all()
                    assert Decimal(
                        reporting.availability(variant.id).available_quantity
                    ) == Decimal("9")
                    assert (
                        reporting.reconciliation(page=1, per_page=20, variant_id=variant.id)[1] == 0
                    )
            finally:
                outer.rollback()
    finally:
        engine.dispose()
