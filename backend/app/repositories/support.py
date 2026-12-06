"""Scoped support and knowledge queries with deterministic paging."""
from sqlalchemy import func, select

from app.models.ai import KnowledgeArticle
from app.models.support import SupportTicket, TicketMessage
from app.repositories.base import BaseRepository


class SupportRepository(BaseRepository[SupportTicket]):
    def __init__(self, session):
        super().__init__(session, SupportTicket)

    def page(self, *, customer_id, status, limit, offset):
        filters = []
        if customer_id is not None:
            filters.append(SupportTicket.customer_id == customer_id)
        if status is not None:
            filters.append(SupportTicket.status == status)
        return self._filtered_page(
            *filters, limit=limit, offset=offset,
            order_by=(SupportTicket.updated_at.desc(), SupportTicket.id.desc()),
        )

    def ticket(self, ticket_id, *, customer_id, lock=False):
        query = select(SupportTicket).where(SupportTicket.id == ticket_id)
        if customer_id is not None:
            query = query.where(SupportTicket.customer_id == customer_id)
        if lock:
            query = query.with_for_update()
        return self.session.scalar(query)

    def messages(self, ticket_id, *, staff):
        filters = [TicketMessage.ticket_id == ticket_id]
        if not staff:
            filters.append(TicketMessage.visibility == "public")
        total = int(self.session.scalar(select(func.count()).select_from(TicketMessage).where(*filters)) or 0)
        query = select(TicketMessage).where(*filters).order_by(
            TicketMessage.created_at.desc(), TicketMessage.id.desc(),
        ).limit(100)
        return list(reversed(list(self.session.scalars(query)))), total


class KnowledgeManagementRepository(BaseRepository[KnowledgeArticle]):
    def __init__(self, session):
        super().__init__(session, KnowledgeArticle)

    def page(self, *, limit, offset):
        return self._filtered_page(limit=limit, offset=offset,
                                   order_by=(KnowledgeArticle.updated_at.desc(), KnowledgeArticle.id.desc()))
