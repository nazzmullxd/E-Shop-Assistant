"""Customer-owned assistant conversation and usage persistence."""

from __future__ import annotations

from datetime import UTC, date, datetime

from sqlalchemy import case, delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models.ai import AIConversation, AIConversationMessage, CustomerAIUsage
from app.models.identity import User


class CustomerAssistantRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def consume_usage(
        self,
        *,
        customer_id: int,
        now: datetime | None = None,
    ) -> tuple[int, int]:
        """Atomically consume one daily and hourly request slot in PostgreSQL."""
        moment = now or datetime.now(UTC)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        day_bucket: date = moment.date()
        hour_bucket = moment.replace(minute=0, second=0, microsecond=0)
        table = CustomerAIUsage.__table__
        excluded = pg_insert(table).excluded
        statement = (
            pg_insert(table)
            .values(
                customer_id=customer_id,
                day_bucket=day_bucket,
                daily_requests=1,
                hour_bucket=hour_bucket,
                hourly_requests=1,
                updated_at=moment,
            )
            .on_conflict_do_update(
                index_elements=[table.c.customer_id],
                set_={
                    "day_bucket": excluded.day_bucket,
                    "daily_requests": case(
                        (table.c.day_bucket == excluded.day_bucket, table.c.daily_requests + 1),
                        else_=1,
                    ),
                    "hour_bucket": excluded.hour_bucket,
                    "hourly_requests": case(
                        (table.c.hour_bucket == excluded.hour_bucket, table.c.hourly_requests + 1),
                        else_=1,
                    ),
                    "updated_at": excluded.updated_at,
                },
            )
            .returning(table.c.daily_requests, table.c.hourly_requests)
        )
        row = self.session.execute(statement).one()
        return int(row.daily_requests), int(row.hourly_requests)

    def lock_customer(self, *, customer_id: int) -> None:
        """Serialize conversation creation against the per-customer cap."""
        self.session.scalar(select(User.id).where(User.id == customer_id).with_for_update())

    def create_conversation(self, *, customer_id: int, title: str) -> AIConversation:
        now = datetime.now(UTC)
        conversation = AIConversation(
            customer_id=customer_id,
            title=title[:120] or "Shopping conversation",
            created_at=now,
            updated_at=now,
            last_message_at=now,
        )
        self.session.add(conversation)
        self.session.flush()
        return conversation

    def get_owned_conversation(
        self,
        *,
        conversation_id: int,
        customer_id: int,
        for_update: bool = False,
    ) -> AIConversation | None:
        statement = select(AIConversation).where(
            AIConversation.id == conversation_id,
            AIConversation.customer_id == customer_id,
        )
        if for_update:
            statement = statement.with_for_update()
        return self.session.scalar(statement)

    def count_conversations(self, *, customer_id: int) -> int:
        statement = (
            select(func.count())
            .select_from(AIConversation)
            .where(AIConversation.customer_id == customer_id)
        )
        return int(self.session.scalar(statement) or 0)

    def list_conversations(
        self,
        *,
        customer_id: int,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[tuple[AIConversation, int]], int]:
        total = self.count_conversations(customer_id=customer_id)
        statement = (
            select(AIConversation, func.count(AIConversationMessage.id))
            .outerjoin(
                AIConversationMessage,
                AIConversationMessage.conversation_id == AIConversation.id,
            )
            .where(AIConversation.customer_id == customer_id)
            .group_by(AIConversation.id)
            .order_by(AIConversation.last_message_at.desc(), AIConversation.id.desc())
            .limit(max(1, min(limit, 50)))
            .offset(max(0, offset))
        )
        rows = self.session.execute(statement).all()
        return [(row[0], int(row[1])) for row in rows], total

    def count_messages(self, *, conversation_id: int) -> int:
        statement = (
            select(func.count())
            .select_from(AIConversationMessage)
            .where(AIConversationMessage.conversation_id == conversation_id)
        )
        return int(self.session.scalar(statement) or 0)

    def list_messages(
        self,
        *,
        conversation_id: int,
        limit: int = 20,
    ) -> list[AIConversationMessage]:
        bounded = max(1, min(limit, 50))
        statement = (
            select(AIConversationMessage)
            .where(AIConversationMessage.conversation_id == conversation_id)
            .order_by(AIConversationMessage.id.desc())
            .limit(bounded)
        )
        return list(reversed(self.session.scalars(statement).all()))

    def append_message(
        self,
        *,
        conversation: AIConversation,
        role: str,
        content: str,
        metadata: dict | None = None,
    ) -> AIConversationMessage:
        now = datetime.now(UTC)
        row = AIConversationMessage(
            conversation_id=conversation.id,
            role=role,
            content=content,
            message_metadata=metadata or {},
            created_at=now,
        )
        conversation.updated_at = now
        conversation.last_message_at = now
        self.session.add(row)
        self.session.flush()
        return row

    def delete_owned_conversation(self, *, conversation_id: int, customer_id: int) -> bool:
        statement = (
            delete(AIConversation)
            .where(
                AIConversation.id == conversation_id,
                AIConversation.customer_id == customer_id,
            )
            .returning(AIConversation.id)
        )
        return self.session.scalar(statement) is not None
