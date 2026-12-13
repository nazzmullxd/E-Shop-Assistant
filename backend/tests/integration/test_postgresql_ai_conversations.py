"""Opt-in PostgreSQL schema, transcript and usage-counter acceptance for MVP 07."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import text

from app.repositories.customer_assistant import CustomerAssistantRepository


def test_mvp07_postgresql_conversation_and_usage_schema(postgres_session):
    revision = postgres_session.scalar(text("SELECT version_num FROM alembic_version"))
    assert revision == "0012_customer_ai_conversations"
    for table in ("ai_conversations", "ai_conversation_messages", "customer_ai_usage"):
        assert (
            postgres_session.scalar(text("SELECT to_regclass(:name)"), {"name": f"public.{table}"})
            is not None
        )


def test_mvp07_postgresql_usage_upsert_and_conversation_cascade(postgres_session):
    transaction = postgres_session.begin()
    try:
        customer_id = postgres_session.execute(
            text(
                "INSERT INTO users (full_name, password_hash, role, is_active) "
                "VALUES ('MVP07 disposable test', 'not-a-real-password-hash', "
                "'customer', true) RETURNING id"
            )
        ).scalar_one()
        repo = CustomerAssistantRepository(postgres_session)
        moment = datetime(2026, 11, 19, 12, 0, tzinfo=UTC)
        assert repo.consume_usage(customer_id=customer_id, now=moment) == (1, 1)
        assert repo.consume_usage(customer_id=customer_id, now=moment) == (2, 2)
        conversation = repo.create_conversation(customer_id=customer_id, title="Disposable test")
        repo.append_message(conversation=conversation, role="user", content="hello")
        repo.append_message(conversation=conversation, role="assistant", content="Hello.")
        assert repo.count_messages(conversation_id=conversation.id) == 2
        repo.delete_owned_conversation(conversation_id=conversation.id, customer_id=customer_id)
        assert repo.count_messages(conversation_id=conversation.id) == 0
    finally:
        transaction.rollback()
