from __future__ import annotations

import os
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, inspect
from sqlalchemy.orm import Session

from app.models.email_outbox import EmailOutboxMessage
from app.repositories.email_outbox import EmailOutboxRepository

pytestmark = pytest.mark.integration


def test_email_outbox_schema_and_skip_locked_claim_are_postgresql_native():
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests.")

    engine = create_engine(database_url, pool_pre_ping=True)
    message_id = f"<integration-{uuid4()}@outbox.eshop-assistant>"
    inserted_id = None
    try:
        with engine.begin() as connection:
            if connection.dialect.name != "postgresql":
                pytest.fail("TEST_DATABASE_URL must use PostgreSQL.")
            inspector = inspect(connection)
            if not inspector.has_table("email_outbox_messages"):
                pytest.fail(
                    "Apply Alembic revision 0007 before running the email-outbox integration test."
                )
            result = connection.execute(
                EmailOutboxMessage.__table__.insert()
                .values(
                    message_id=message_id,
                    purpose="password_changed",
                    encrypted_payload=b"integration-ciphertext",
                    payload_nonce=b"0123456789ab",
                    encryption_version=1,
                    status="pending",
                    attempt_count=0,
                    max_attempts=8,
                    available_at=datetime.now(UTC),
                )
                .returning(EmailOutboxMessage.id)
            )
            inserted_id = result.scalar_one()

        first = Session(engine, autoflush=False, expire_on_commit=False)
        second = Session(engine, autoflush=False, expire_on_commit=False)
        try:
            first_claim = EmailOutboxRepository(first).claim_due(
                worker_id="integration-worker-1", limit=1, lease_seconds=300
            )
            second_claim = EmailOutboxRepository(second).claim_due(
                worker_id="integration-worker-2", limit=1, lease_seconds=300
            )
            assert len(first_claim) == 1
            assert first_claim[0].id == inserted_id
            assert second_claim == []
            first.commit()
            second.commit()
        finally:
            first.rollback()
            second.rollback()
            first.close()
            second.close()
    finally:
        if inserted_id is not None:
            with engine.begin() as connection:
                connection.execute(
                    delete(EmailOutboxMessage.__table__).where(EmailOutboxMessage.id == inserted_id)
                )
        engine.dispose()
