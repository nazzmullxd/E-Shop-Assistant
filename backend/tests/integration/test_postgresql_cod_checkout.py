"""Opt-in disposable PostgreSQL COD checkout/FEFO persistence acceptance.

Set TEST_DATABASE_URL to a throwaway PostgreSQL database migrated through 0012.
A dedicated outer transaction rolls back every fixture row. This is *not* a
multi-connection concurrency or migration deployment acceptance substitute.
"""

from __future__ import annotations

import importlib.util
import os
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.errors import ResourceNotFoundError
from app.models.catalog import Product, ProductVariant
from app.models.commerce import Cart, CartItem, CheckoutRequest, Order
from app.models.delivery import CustomerAddress, DeliveryZone, DeliveryZoneCoverage
from app.models.identity import User
from app.models.inventory import InventoryBatch, InventoryReservation
from app.schemas.orders import CODCheckoutRequest
from app.services.checkout import CODCheckoutService

pytestmark = pytest.mark.integration


def test_postgresql_cod_checkout_fefo_replay_and_rollback():
    url = os.getenv("TEST_DATABASE_URL")
    if not url or importlib.util.find_spec("psycopg") is None:
        pytest.skip("Needs disposable TEST_DATABASE_URL with PostgreSQL driver and revision 0012.")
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
                    bind=conn,
                    join_transaction_mode="create_savepoint",
                    expire_on_commit=False,
                    autoflush=False,
                ) as session:
                    suffix = uuid4().hex[:12]
                    alice = User(
                        full_name="QA Buyer",
                        username=f"qa_{suffix}",
                        email=f"qa_{suffix}@example.invalid",
                        password_hash="test",
                        role="customer",
                        is_active=True,
                    )
                    bob = User(
                        full_name="QA Other",
                        username=f"qb_{suffix}",
                        email=f"qb_{suffix}@example.invalid",
                        password_hash="test",
                        role="customer",
                        is_active=True,
                    )
                    product = Product(name="QA Tea", slug=f"qa-tea-{suffix}", is_active=True)
                    zone = DeliveryZone(
                        name="QA Zone",
                        code=f"qa-{suffix}",
                        delivery_fee=Decimal("25.00"),
                        minimum_order_amount=Decimal("0.00"),
                        is_active=True,
                    )
                    session.add_all([alice, bob, product, zone])
                    session.flush()
                    session.add(
                        DeliveryZoneCoverage(
                            delivery_zone_id=zone.id, city_key="dhaka", is_active=True
                        )
                    )
                    addr = CustomerAddress(
                        user_id=alice.id,
                        recipient_name="QA Buyer",
                        phone="01000000000",
                        address_line1="QA Road",
                        city="Dhaka",
                        is_default=True,
                    )
                    variant = ProductVariant(
                        product_id=product.id,
                        sku=f"QA-{suffix}",
                        variant_name="Tea bag",
                        unit_code="piece",
                        price=Decimal("19.50"),
                        is_active=True,
                        allow_fractional_quantity=False,
                    )
                    session.add_all([addr, variant])
                    session.flush()
                    a = InventoryBatch(
                        variant_id=variant.id,
                        received_quantity=Decimal("1"),
                        remaining_quantity=Decimal("1"),
                        status="available",
                        expiry_date=date.today() + timedelta(days=7),
                    )
                    b = InventoryBatch(
                        variant_id=variant.id,
                        received_quantity=Decimal("5"),
                        remaining_quantity=Decimal("5"),
                        status="available",
                        expiry_date=date.today() + timedelta(days=14),
                    )
                    cart = Cart(user_id=alice.id, status="active")
                    session.add_all([a, b, cart])
                    session.flush()
                    session.add(
                        CartItem(cart_id=cart.id, variant_id=variant.id, quantity=Decimal("3"))
                    )
                    session.flush()
                    checkout = CODCheckoutService(uow=SqlAlchemyUnitOfWork(session))
                    principal = SimpleNamespace(user=SimpleNamespace(id=alice.id, role="customer"))
                    cmd = CODCheckoutRequest(address_id=addr.id)
                    result = checkout.place_order(
                        principal=principal, payload=cmd, idempotency_key="qa-test-unique-123"
                    )
                    assert result.total_amount == Decimal("83.50")
                    assert result.subtotal_amount == Decimal("58.50")
                    assert result.payment_status == "unpaid"
                    assert (
                        session.scalar(
                            select(func.count())
                            .select_from(Order)
                            .where(Order.customer_id == alice.id)
                        )
                        == 1
                    )
                    holds = list(
                        session.scalars(
                            select(InventoryReservation).where(
                                InventoryReservation.order_item_id
                                == checkout.uow.orders.get_for_customer(
                                    order_id=result.order_id, customer_id=alice.id
                                )
                                .items[0]
                                .id
                            )
                        ).all()
                    )
                    assert sorted(Decimal(x.reserved_quantity) for x in holds) == [
                        Decimal("1"),
                        Decimal("2"),
                    ]
                    assert all(x.status == "reserved" for x in holds)
                    assert session.get(InventoryBatch, a.id).remaining_quantity == Decimal("1")
                    assert checkout.place_order(
                        principal=principal, payload=cmd, idempotency_key="qa-test-unique-123"
                    ).replayed
                    assert (
                        session.scalar(
                            select(func.count())
                            .select_from(CheckoutRequest)
                            .where(CheckoutRequest.customer_id == alice.id)
                        )
                        == 1
                    )
                    assert session.get(Cart, cart.id).status == "converted"
                    # A populated cart reaches the ownership check being tested.
                    bob_cart = Cart(user_id=bob.id, status="active")
                    session.add(bob_cart)
                    session.flush()
                    session.add(
                        CartItem(cart_id=bob_cart.id, variant_id=variant.id, quantity=Decimal("1"))
                    )
                    session.flush()
                    with pytest.raises(ResourceNotFoundError):
                        CODCheckoutService(uow=SqlAlchemyUnitOfWork(session)).place_order(
                            principal=SimpleNamespace(
                                user=SimpleNamespace(id=bob.id, role="customer")
                            ),
                            payload=CODCheckoutRequest(address_id=addr.id),
                            idempotency_key="qa-another-key-123",
                        )
            finally:
                outer.rollback()
    finally:
        engine.dispose()
