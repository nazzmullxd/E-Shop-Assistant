"""Opt-in PostgreSQL checks for published knowledge retrieval and AI-run telemetry."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from app.models.ai import AIRun, KnowledgeArticle
from app.repositories.knowledge import KnowledgeArticleRepository


def test_published_article_search_and_ai_run_trace_persist_then_rollback(postgres_session):
    suffix = uuid4().hex
    article = KnowledgeArticle(
        slug=f"mvp06-test-{suffix}",
        title=f"MVP assistant delivery help {suffix}",
        category="delivery",
        content="Delivery serviceability is checked against the saved address.",
        is_published=True,
        published_at=datetime.now(UTC),
    )
    unpublished = KnowledgeArticle(
        slug=f"mvp06-hidden-{suffix}",
        title=f"Hidden assistant content {suffix}",
        category="internal",
        content="This draft must not be retrieved by customers.",
        is_published=False,
    )
    postgres_session.add_all([article, unpublished])
    postgres_session.flush()

    found = KnowledgeArticleRepository(postgres_session).search_published(
        query="delivery address",
        limit=3,
    )
    assert any(item.id == article.id for item in found)
    assert all(item.id != unpublished.id for item in found)

    run = AIRun(
        assistant_type="customer",
        requested_by=None,
        provider="local_fallback",
        model="grounded-fallback-v1",
        prompt_version="customer-shopping-assistant-v1",
        status="completed",
        request_summary="intent=faq; message_chars=24; products=0; articles=1",
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
    )
    postgres_session.add(run)
    postgres_session.flush()
    assert run.id is not None

    # The fixture owns a disposable transaction; never leave acceptance rows behind.
    postgres_session.rollback()
