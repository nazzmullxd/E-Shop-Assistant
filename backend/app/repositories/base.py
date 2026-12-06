"""Small, explicit SQLAlchemy repository primitives.

Repositories own query construction and persistence operations. They never
commit or roll back; transaction boundaries belong to the Unit of Work.
"""

from __future__ import annotations

from typing import Generic, TypeVar

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.db.base import Base

ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository(Generic[ModelT]):
    """Common persistence operations for one SQLAlchemy mapped model."""

    def __init__(self, session: Session, model: type[ModelT]) -> None:
        self.session = session
        self.model = model

    def get(self, record_id: int) -> ModelT | None:
        """Return a record by primary key, or ``None`` when it does not exist."""
        return self.session.get(self.model, record_id)

    def add(self, entity: ModelT) -> ModelT:
        """Stage an entity for insertion; the caller controls the transaction."""
        self.session.add(entity)
        return entity

    def delete(self, entity: ModelT) -> None:
        """Stage an entity for deletion; the caller controls the transaction."""
        self.session.delete(entity)

    def flush(self) -> None:
        """Flush pending changes without committing the surrounding transaction."""
        self.session.flush()

    def count(self) -> int:
        """Return the total row count for this model."""
        statement = select(func.count()).select_from(self.model)
        return int(self.session.scalar(statement) or 0)

    def _filtered_page(self, *filters: ColumnElement[bool], offset: int, limit: int,
                       order_by: tuple) -> tuple[list[ModelT], int]:
        """Count and page the same model with identical predicates, count first."""
        total = int(self.session.scalar(select(func.count()).select_from(self.model).where(*filters)) or 0)
        statement = select(self.model).where(*filters).order_by(*order_by).offset(offset).limit(limit)
        return list(self.session.scalars(statement).all()), total

    def list_all(self, *, offset: int = 0, limit: int = 100) -> list[ModelT]:
        """Return a bounded page of records in primary-key order."""
        primary_key_attributes = [
            getattr(self.model, column.key)
            for column in self.model.__table__.primary_key.columns
        ]
        statement = (
            select(self.model)
            .order_by(*primary_key_attributes)
            .offset(offset)
            .limit(limit)
        )
        return list(self.session.scalars(statement).all())

    def refresh(self, entity: ModelT) -> ModelT:
        """Refresh an entity from the current transaction."""
        self.session.refresh(entity)
        return entity
