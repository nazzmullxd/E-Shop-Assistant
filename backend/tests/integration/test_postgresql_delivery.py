"""Opt-in PostgreSQL acceptance for delivery fees and immutable order snapshots.

Requires TEST_DATABASE_URL pointing to a disposable database migrated through
0011. All fixture writes are enclosed in an outer transaction and rolled back.
"""

from __future__ import annotations

import importlib.util
import os
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.models.catalog import Product, ProductVariant
from app.models.commerce import Cart, CartItem, Order
from app.models.delivery import CustomerAddress, DeliveryZone, DeliveryZoneCoverage
from app.models.identity import User
from app.models.inventory import InventoryBatch
from app.schemas.orders import CODCheckoutRequest
from app.services.checkout import CODCheckoutService
from app.services.customer_cart import CustomerCartService
from app.services.delivery_serviceability import DeliveryConfigurationService

pytestmark = pytest.mark.integration


def test_postgresql_delivery_quote_checkout_snapshot_and_zone_price_update():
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
                        full_name="MVP Delivery Customer",
                        username=f"mvp5c_{suffix}",
                        email=f"mvp5c_{suffix}@example.invalid",
                        password_hash="test-only",
                        role="customer",
                        is_active=True,
                    )
                    manager = User(
                        full_name="MVP Delivery Manager",
                        username=f"mvp5m_{suffix}",
                        email=f"mvp5m_{suffix}@example.invalid",
                        password_hash="test-only",
                        role="manager",
                        is_active=True,
                    )
                    product = Product(
                        name="MVP Delivery Rice", slug=f"mvp5-rice-{suffix}", is_active=True
                    )
                    zone = DeliveryZone(
                        name="MVP Delivery Zone",
                        code=f"mvp5-{suffix}",
                        delivery_fee=Decimal("20.00"),
                        minimum_order_amount=Decimal("0.00"),
                        free_delivery_threshold=Decimal("500.00"),
                        is_active=True,
                    )
                    session.add_all([customer, manager, product, zone])
                    session.flush()
                    session.add(
                        DeliveryZoneCoverage(
                            delivery_zone_id=zone.id,
                            city_key="dhaka",
                            area_key="uttara",
                            is_active=True,
                        )
                    )
                    address = CustomerAddress(
                        user_id=customer.id,
                        recipient_name="MVP Delivery Customer",
                        phone="01700000000",
                        address_line1="MVP QA Road",
                        city="Dhaka",
                        area="Uttara",
                        postal_code="1230",
                        is_default=True,
                    )
                    variant = ProductVariant(
                        product_id=product.id,
                        sku=f"MVP5-{suffix}",
                        variant_name="1 kg",
                        unit_code="kg",
                        price=Decimal("75.00"),
                        is_active=True,
                        allow_fractional_quantity=False,
                    )
                    session.add_all([address, variant])
                    session.flush()
                    batch = InventoryBatch(
                        variant_id=variant.id,
                        received_quantity=Decimal("10"),
                        remaining_quantity=Decimal("10"),
                        status="available",
                        expiry_date=session.scalar(select(func.current_date()))
                        + timedelta(days=60),
                    )
                    cart = Cart(user_id=customer.id, status="active")
                    session.add_all([batch, cart])
                    session.flush()
                    session.add(
                        CartItem(cart_id=cart.id, variant_id=variant.id, quantity=Decimal("2"))
                    )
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

                    before_checkout = CustomerCartService(
                        uow=SqlAlchemyUnitOfWork(session),
                    ).get_delivery_quote(principal=customer_principal, address_id=address.id)
                    assert before_checkout.serviceable
                    assert before_checkout.delivery_fee == Decimal("20.00")
                    assert before_checkout.total_amount == Decimal("170.00")

                    placed = CODCheckoutService(uow=SqlAlchemyUnitOfWork(session)).place_order(
                        principal=customer_principal,
                        payload=CODCheckoutRequest(address_id=address.id),
                        idempotency_key=f"mvp5-checkout-{suffix}-001",
                    )
                    assert placed.delivery_fee == Decimal("20.00")
                    assert placed.total_amount == Decimal("170.00")
                    persisted_order = session.get(Order, placed.order_id)
                    assert persisted_order.delivery_fee == Decimal("20.00")
                    assert persisted_order.total_amount == Decimal("170.00")

                    configured_zones = DeliveryConfigurationService(
                        uow=SqlAlchemyUnitOfWork(session),
                    ).list_zones(principal=manager_principal)
                    assert any(row.id == zone.id and count == 1 for row, count in configured_zones)

                    updated_zone, _ = DeliveryConfigurationService(
                        uow=SqlAlchemyUnitOfWork(session),
                    ).update_zone(
                        principal=manager_principal,
                        zone_id=zone.id,
                        changes={"delivery_fee": Decimal("35.00")},
                    )
                    assert updated_zone.delivery_fee == Decimal("35.00")
                    session.refresh(persisted_order)
                    assert persisted_order.delivery_fee == Decimal("20.00")
                    assert persisted_order.total_amount == Decimal("170.00")

                    # The next customer's live quote uses the updated charge, while
                    # the already-created order keeps its historical checkout snapshot.
                    new_cart = Cart(user_id=customer.id, status="active")
                    session.add(new_cart)
                    session.flush()
                    session.add(
                        CartItem(cart_id=new_cart.id, variant_id=variant.id, quantity=Decimal("1"))
                    )
                    session.flush()
                    next_quote = CustomerCartService(
                        uow=SqlAlchemyUnitOfWork(session),
                    ).get_delivery_quote(principal=customer_principal, address_id=address.id)
                    assert next_quote.delivery_fee == Decimal("35.00")
                    assert next_quote.total_amount == Decimal("110.00")
            finally:
                outer.rollback()
    finally:
        engine.dispose()
