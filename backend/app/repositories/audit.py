"""Read-only repository operations for restricted authentication audit history."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import and_
from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.repositories.base import BaseRepository


class AuditLogRepository(BaseRepository[AuditLog]):
    def __init__(self, session: Session) -> None:
        super().__init__(session, AuditLog)

    def list_authentication_events(
        self,
        *,
        offset: int = 0,
        limit: int = 25,
        action: str | None = None,
        actor_user_id: int | None = None,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
    ) -> tuple[list[AuditLog], int]:
        filters = [AuditLog.entity_type == "authentication", AuditLog.action.like("auth.%")]
        if action:
            filters.append(AuditLog.action == action)
        if actor_user_id is not None:
            filters.append(AuditLog.actor_user_id == actor_user_id)
        if from_date is not None:
            filters.append(AuditLog.created_at >= from_date)
        if to_date is not None:
            filters.append(AuditLog.created_at < to_date)
        return self._filtered_page(
            and_(*filters),
            offset=offset,
            limit=limit,
            order_by=(AuditLog.created_at.desc(), AuditLog.id.desc()),
        )
