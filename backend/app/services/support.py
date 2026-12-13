"""Customer support and published help using the existing data model."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy.exc import IntegrityError

from app.errors import (
    BusinessConflictError,
    PermissionDeniedError,
    ResourceNotFoundError,
    rollback_on_error,
)
from app.models.ai import KnowledgeArticle
from app.models.audit import AuditLog
from app.models.support import SupportTicket, TicketEvent, TicketMessage
from app.schemas.support import ArticleRead, TicketDetail, TicketMessageRead, TicketRead
from app.security.permissions import Permission, ensure_role_has_permissions
from app.services.authorization import authorized_actor


class SupportService:
    def __init__(self, uow):
        self.uow = uow
        self.repo = uow.support

    def _actor(self, principal, permission, *, staff, lock=False):
        actor = authorized_actor(self.uow, principal, permission, lock=lock)
        if not staff and actor.role != "customer":
            raise PermissionDeniedError()
        return actor

    def _ticket(self, ticket_id, actor, *, staff, lock=False):
        ticket = self.repo.ticket(ticket_id, customer_id=None if staff else actor.id, lock=lock)
        if ticket is None:
            raise ResourceNotFoundError("Support request")
        return ticket

    def list(self, principal, *, staff, status=None, limit=20, offset=0):
        permission = (
            Permission.SUPPORT_TICKETS_READ if staff else Permission.CUSTOMER_SUPPORT_READ_OWN
        )
        actor = self._actor(principal, permission, staff=staff)
        rows, total = self.repo.page(
            customer_id=None if staff else actor.id, status=status, limit=limit, offset=offset
        )
        return {
            "items": [TicketRead.model_validate(row) for row in rows],
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    def detail(self, principal, ticket_id, *, staff):
        permission = (
            Permission.SUPPORT_TICKETS_READ if staff else Permission.CUSTOMER_SUPPORT_READ_OWN
        )
        actor = self._actor(principal, permission, staff=staff)
        return self._detail(self._ticket(ticket_id, actor, staff=staff), staff=staff)

    def _detail(self, ticket, *, staff):
        rows, total = self.repo.messages(ticket.id, staff=staff)
        return TicketDetail(
            ticket=TicketRead.model_validate(ticket),
            total_messages=total,
            messages=[
                TicketMessageRead(
                    id=row.id,
                    body=row.body,
                    created_at=row.created_at,
                    from_staff=row.sender_user_id != ticket.customer_id,
                    internal=row.visibility == "internal",
                )
                for row in rows
            ],
        )

    def create(self, principal, payload):
        with rollback_on_error(self.uow):
            actor = self._actor(
                principal, Permission.CUSTOMER_SUPPORT_CREATE, staff=False, lock=True
            )
            if (
                payload.order_id is not None
                and self.uow.orders.get_for_customer(
                    order_id=payload.order_id,
                    customer_id=actor.id,
                )
                is None
            ):
                raise ResourceNotFoundError("Order")
            now = datetime.now(UTC)
            ticket = self.repo.add(
                SupportTicket(
                    ticket_number="SS-" + uuid4().hex.upper(),
                    customer_id=actor.id,
                    order_id=payload.order_id,
                    subject=payload.subject,
                    status="open",
                    priority="normal",
                    created_at=now,
                    updated_at=now,
                )
            )
            self.uow.flush()
            self.uow.session.add(
                TicketMessage(
                    ticket_id=ticket.id,
                    sender_user_id=actor.id,
                    body=payload.message,
                    visibility="public",
                    created_at=now,
                )
            )
            self._event(ticket, actor.id, "created", None, {"status": "open"})
            self.uow.flush()
            result = self._detail(ticket, staff=False)
            self.uow.commit()
            return result

    def reply(self, principal, ticket_id, payload, *, staff):
        with rollback_on_error(self.uow):
            permission = (
                Permission.SUPPORT_TICKETS_REPLY if staff else Permission.CUSTOMER_SUPPORT_REPLY_OWN
            )
            actor = self._actor(principal, permission, staff=staff, lock=True)
            internal = staff and payload.internal
            if internal:
                ensure_role_has_permissions(actor.role, Permission.SUPPORT_TICKETS_INTERNAL_NOTE)
            ticket = self._ticket(ticket_id, actor, staff=staff, lock=True)
            if ticket.status == "closed":
                raise BusinessConflictError(
                    "This request is closed. Create a new request for further help."
                )
            now = datetime.now(UTC)
            self.uow.session.add(
                TicketMessage(
                    ticket_id=ticket.id,
                    sender_user_id=actor.id,
                    body=payload.message,
                    visibility="internal" if internal else "public",
                    created_at=now,
                )
            )
            ticket.updated_at = now
            if not staff and ticket.status in {"resolved", "waiting_customer"}:
                old_status = ticket.status
                ticket.status, ticket.resolved_at = "open", None
                self._event(
                    ticket, actor.id, "status_changed", {"status": old_status}, {"status": "open"}
                )
            self._event(ticket, actor.id, "internal_note" if internal else "replied", None, None)
            self.uow.flush()
            result = self._detail(ticket, staff=staff)
            self.uow.commit()
            return result

    def update(self, principal, ticket_id, payload):
        with rollback_on_error(self.uow):
            actor = self._actor(principal, Permission.SUPPORT_TICKETS_UPDATE, staff=True, lock=True)
            ticket = self._ticket(ticket_id, actor, staff=True, lock=True)
            old_status = ticket.status
            ticket.status, ticket.updated_at = payload.status, datetime.now(UTC)
            ticket.resolved_at = (
                ticket.updated_at if payload.status in {"resolved", "closed"} else None
            )
            self._event(
                ticket,
                actor.id,
                "status_changed",
                {"status": old_status},
                {"status": ticket.status},
            )
            self.uow.flush()
            result = self._detail(ticket, staff=True)
            self.uow.commit()
            return result

    def _event(self, ticket, actor_id, event_type, before, after):
        self.uow.session.add(
            TicketEvent(
                ticket_id=ticket.id,
                actor_user_id=actor_id,
                event_type=event_type,
                old_value=before,
                new_value=after,
            )
        )


class KnowledgeManagementService:
    def __init__(self, uow):
        self.uow = uow
        self.repo = uow.knowledge_articles

    def list(self, principal, *, limit=20, offset=0):
        authorized_actor(self.uow, principal, Permission.KNOWLEDGE_BASE_MANAGE, lock=False)
        rows, total = self.repo.page(limit=limit, offset=offset)
        return {
            "items": [ArticleRead.model_validate(row) for row in rows],
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    def save(self, principal, payload, *, article_id=None):
        with rollback_on_error(self.uow):
            actor = authorized_actor(
                self.uow, principal, Permission.KNOWLEDGE_BASE_MANAGE, lock=True
            )
            article = (
                KnowledgeArticle() if article_id is None else self.repo.get_for_update(article_id)
            )
            if article is None:
                raise ResourceNotFoundError("Help article")
            for key, value in payload.model_dump().items():
                setattr(article, key, value)
            article.updated_by, article.updated_at = actor.id, datetime.now(UTC)
            article.published_at = article.updated_at if article.is_published else None
            self.uow.session.add(article)
            try:
                self.uow.flush()
            except IntegrityError as exc:
                raise BusinessConflictError("An article already uses this slug.") from exc
            self.uow.session.add(
                AuditLog(
                    actor_user_id=actor.id,
                    action="knowledge.saved",
                    entity_type="knowledge_article",
                    entity_id=str(article.id),
                    after_data={"is_published": article.is_published},
                )
            )
            result = ArticleRead.model_validate(article)
            self.uow.commit()
            return result
