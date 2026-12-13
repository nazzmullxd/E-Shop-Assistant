"""Opt-in Phase 9.3 live transaction test, disposable PostgreSQL ONLY.

Uses one enclosing rolled-back transaction; service commits are SAVEPOINT
releases. No records persist, even on success. Requires Alembic revision 0012.
"""

from __future__ import annotations

import os
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.errors import BusinessConflictError
from app.models.catalog import Product, ProductVariant
from app.models.identity import User
from app.models.inventory import InventoryBatch, InventoryMovement, InventoryOperationRequest
from app.schemas.inventory_contracts import (
    BatchStatusChangeRequest,
    StockAdjustmentRequest,
    StockReceiptRequest,
)
from app.services.inventory_writes import InventoryWriteService

pytestmark = pytest.mark.integration


def test_real_postgres_adjustment_idempotency_batch_guards_and_audit():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires TEST_DATABASE_URL for a disposable migrated PostgreSQL instance.")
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
                    token = uuid4().hex[:18]
                    user = User(
                        full_name="Isolated QA",
                        username=f"qa_adjust_{token}",
                        email=f"qa_adjust_{token}@example.invalid",
                        password_hash="not-a-login",
                        role="inventory",
                        is_active=True,
                    )
                    product = Product(
                        name="Isolated QA Stock",
                        slug=f"qa-adjust-{token}",
                        requires_expiry_tracking=False,
                        is_active=False,
                    )
                    session.add_all([user, product])
                    session.flush()
                    variant = ProductVariant(
                        product_id=product.id,
                        variant_name="QA unit",
                        sku=f"QA-AD-{token}",
                        unit_code="piece",
                        price=Decimal("1"),
                        is_active=True,
                        allow_fractional_quantity=False,
                    )
                    session.add(variant)
                    session.flush()
                    who = SimpleNamespace(user=SimpleNamespace(id=user.id))
                    uow = SqlAlchemyUnitOfWork(session)
                    receiving = InventoryWriteService(uow)
                    adjustments = InventoryWriteService(uow)
                    initial = receiving.receive(
                        principal=who,
                        variant_id=variant.id,
                        payload=StockReceiptRequest(quantity="10", batch_code=f"AD-{token}"),
                        idempotency_key="qa-adjust-receipt-0001",
                    )
                    batch_id = initial.batch.id
                    payload = StockAdjustmentRequest(
                        movement_type="damage", quantity="3", reason="Damaged pack"
                    )
                    first = adjustments.adjust(
                        principal=who,
                        batch_id=batch_id,
                        payload=payload,
                        idempotency_key="qa-adjust-0001",
                    )
                    repeated = adjustments.adjust(
                        principal=who,
                        batch_id=batch_id,
                        payload=payload,
                        idempotency_key="qa-adjust-0001",
                    )
                    assert first.batch.remaining_quantity == Decimal("7")
                    assert repeated.replayed and repeated.movement.id == first.movement.id
                    assert session.get(InventoryBatch, batch_id).remaining_quantity == Decimal("7")
                    with pytest.raises(BusinessConflictError):
                        adjustments.adjust(
                            principal=who,
                            batch_id=batch_id,
                            payload=StockAdjustmentRequest(
                                movement_type="damage", quantity="4", reason="Damaged pack"
                            ),
                            idempotency_key="qa-adjust-0001",
                        )
                    assert session.get(InventoryBatch, batch_id).remaining_quantity == Decimal("7")
                    accepted = adjustments.change_status(
                        principal=who,
                        batch_id=batch_id,
                        payload=BatchStatusChangeRequest(status="quarantined", reason="Inspection"),
                    )
                    assert accepted.changed
                    with pytest.raises(BusinessConflictError):
                        adjustments.adjust(
                            principal=who,
                            batch_id=batch_id,
                            payload=StockAdjustmentRequest(
                                movement_type="adjustment_in",
                                quantity="1",
                                reason="Count correction",
                            ),
                            idempotency_key="qa-adjust-0002",
                        )
                    unchanged = adjustments.change_status(
                        principal=who,
                        batch_id=batch_id,
                        payload=BatchStatusChangeRequest(status="quarantined", reason="Inspection"),
                    )
                    assert unchanged.changed is False
                    assert session.get(InventoryBatch, batch_id).status == "quarantined"
                    assert (
                        len(
                            list(
                                session.scalars(
                                    select(InventoryMovement).where(
                                        InventoryMovement.batch_id == batch_id
                                    )
                                )
                            )
                        )
                        == 2
                    )
                    assert (
                        len(
                            list(
                                session.scalars(
                                    select(InventoryOperationRequest).where(
                                        InventoryOperationRequest.batch_id == batch_id
                                    )
                                )
                            )
                        )
                        == 2
                    )
                finally:
                    session.close()
            finally:
                outer.rollback()
    finally:
        engine.dispose()
