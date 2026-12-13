"""Opt-in: only TEST_DATABASE_URL for a disposable PostgreSQL instance.

Writes are confined to an enclosing transaction and rolled back; receipt UOW
commits are converted to SAVEPOINT releases, not persistent commits. No seed
records are left behind. Apply revision 0012 before running these tests.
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
from app.errors import BusinessConflictError
from app.models.catalog import Product, ProductVariant
from app.models.identity import User
from app.models.inventory import InventoryBatch, InventoryMovement, InventoryOperationRequest
from app.schemas.inventory_contracts import StockReceiptRequest
from app.services.inventory_writes import InventoryWriteService

pytestmark = pytest.mark.integration


def test_live_receipt_movement_replay_and_transactional_rollback():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL pointing only to a disposable PostgreSQL database.")
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            assert connection.dialect.name == "postgresql"
            assert (
                connection.scalar(text("SELECT version_num FROM alembic_version"))
                == "0012_customer_ai_conversations"
            )
            enclosing = connection.begin() if not connection.in_transaction() else None
            # Query above may have opened a transaction. Explicitly roll it back
            # to start one outer transaction for all test rows.
            if enclosing is None:
                connection.rollback()
                enclosing = connection.begin()
            try:
                session = Session(
                    bind=connection,
                    join_transaction_mode="create_savepoint",
                    expire_on_commit=False,
                )
                try:
                    label = uuid4().hex[:20]
                    actor = User(
                        full_name="Isolated Stock QA",
                        username=f"stockqa_{label}",
                        email=f"stockqa_{label}@example.invalid",
                        password_hash="not-a-login",
                        role="inventory",
                        is_active=True,
                    )
                    product = Product(
                        name="Ephemeral QA Product",
                        slug=f"qa-stock-{label}",
                        requires_expiry_tracking=False,
                        is_active=False,
                    )
                    session.add_all([actor, product])
                    session.flush()
                    variant = ProductVariant(
                        product_id=product.id,
                        variant_name="Test unit",
                        sku=f"QA-{label}",
                        unit_code="piece",
                        price=Decimal("1.00"),
                        allow_fractional_quantity=False,
                        is_active=True,
                    )
                    session.add(variant)
                    session.flush()
                    who = SimpleNamespace(user=SimpleNamespace(id=actor.id))
                    uow = SqlAlchemyUnitOfWork(session)
                    service = InventoryWriteService(uow)
                    payload = StockReceiptRequest(quantity="4", batch_code=f"lot-{label}".upper())
                    first = service.receive(
                        principal=who,
                        variant_id=variant.id,
                        payload=payload,
                        idempotency_key="qa-once-only-0001",
                    )
                    again = service.receive(
                        principal=who,
                        variant_id=variant.id,
                        payload=payload,
                        idempotency_key="qa-once-only-0001",
                    )
                    assert first.replayed is False and again.replayed is True
                    assert first.batch.id == again.batch.id
                    assert (
                        session.scalar(
                            select(func.count())
                            .select_from(InventoryBatch)
                            .where(InventoryBatch.variant_id == variant.id)
                        )
                        == 1
                    )
                    assert (
                        session.scalar(
                            select(func.count())
                            .select_from(InventoryMovement)
                            .where(InventoryMovement.variant_id == variant.id)
                        )
                        == 1
                    )
                    assert (
                        session.scalar(
                            select(func.count())
                            .select_from(InventoryOperationRequest)
                            .where(InventoryOperationRequest.actor_user_id == actor.id)
                        )
                        == 1
                    )
                    with pytest.raises(BusinessConflictError):
                        service.receive(
                            principal=who,
                            variant_id=variant.id,
                            payload=StockReceiptRequest(
                                quantity="5", batch_code=f"lot-{label}".upper()
                            ),
                            idempotency_key="qa-once-only-0001",
                        )
                finally:
                    session.close()
            finally:
                enclosing.rollback()  # no application records persist
    finally:
        engine.dispose()
