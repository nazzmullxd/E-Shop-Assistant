"""Opt-in disposable PostgreSQL acceptance for MVP-01. No test data persists.

Set TEST_DATABASE_URL to a disposable database migrated through revision 0012.
This exercises transaction persistence within an outer rollback; it is NOT a
replacement for multi-connection lock/concurrency tests in MVP-11.
"""

from __future__ import annotations

import os
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.models.catalog import Product, ProductVariant
from app.models.commerce import Cart, CartItem
from app.models.identity import User
from app.schemas.cart import CartItemUpsertRequest
from app.services.customer_cart import CustomerCartService

pytestmark = pytest.mark.integration


def test_postgresql_cart_round_trip_and_isolation():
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
                    bind=conn,
                    join_transaction_mode="create_savepoint",
                    expire_on_commit=False,
                    autoflush=False,
                )
                try:
                    token = uuid4().hex[:16]
                    alice = User(
                        full_name="MVP QA A",
                        username=f"cart_a_{token}",
                        email=f"a_{token}@example.invalid",
                        password_hash="test",
                        role="customer",
                        is_active=True,
                    )
                    bob = User(
                        full_name="MVP QA B",
                        username=f"cart_b_{token}",
                        email=f"b_{token}@example.invalid",
                        password_hash="test",
                        role="customer",
                        is_active=True,
                    )
                    product = Product(name="QA Rice", slug=f"qa-cart-rice-{token}", is_active=True)
                    session.add_all([alice, bob, product])
                    session.flush()
                    variant = ProductVariant(
                        product_id=product.id,
                        sku=f"QA-CART-{token}",
                        variant_name="1 kg",
                        unit_code="kg",
                        price=Decimal("45.50"),
                        is_active=True,
                        allow_fractional_quantity=False,
                    )
                    session.add(variant)
                    session.flush()
                    svc = CustomerCartService(uow=SqlAlchemyUnitOfWork(session))
                    a = SimpleNamespace(user=SimpleNamespace(id=alice.id, role="customer"))
                    b = SimpleNamespace(user=SimpleNamespace(id=bob.id, role="customer"))
                    assert svc.get_cart(principal=a).cart_id is None
                    assert [b.code for b in svc.get_quote(principal=a).blockers] == ["empty_cart"]
                    assert svc.get_cart(principal=b).cart_id is None
                    assert (
                        session.scalar(
                            select(func.count()).select_from(Cart).where(Cart.user_id == alice.id)
                        )
                        == 0
                    )
                    first = svc.set_item(
                        principal=a,
                        variant_id=variant.id,
                        payload=CartItemUpsertRequest(quantity="2"),
                    )
                    assert first.cart_id is not None and first.items[0].line_total == Decimal(
                        "91.00"
                    )
                    quote = svc.get_quote(principal=a)
                    assert quote.subtotal_amount == Decimal("91.00")
                    # No received stock, so a cart may exist but checkout is blocked.
                    assert not quote.can_checkout
                    assert [b.code for b in quote.blockers] == ["out_of_stock"]
                    assert svc.get_cart(principal=b).cart_id is None
                    again = svc.set_item(
                        principal=a,
                        variant_id=variant.id,
                        payload=CartItemUpsertRequest(quantity="2.000"),
                    )
                    assert again.cart_id == first.cart_id
                    assert (
                        session.scalar(
                            select(func.count())
                            .select_from(CartItem)
                            .where(CartItem.cart_id == first.cart_id)
                        )
                        == 1
                    )
                    assert svc.delete_item(principal=a, variant_id=variant.id).items == []
                    assert svc.clear_cart(principal=a).items == []
                    assert (
                        session.scalar(
                            select(func.count())
                            .select_from(Cart)
                            .where(Cart.user_id == alice.id, Cart.status == "active")
                        )
                        == 1
                    )
                finally:
                    session.close()
            finally:
                outer.rollback()
    finally:
        engine.dispose()
