from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.unit_of_work import SqlAlchemyUnitOfWork


def test_postgresql_unit_of_work_rolls_back_all_staged_changes(postgres_session: Session) -> None:
    postgres_session.execute(
        text("INSERT INTO phase5_part4_transaction_probe (id, note) VALUES (1, 'rollback-me')")
    )

    SqlAlchemyUnitOfWork(postgres_session).rollback()

    count = postgres_session.scalar(text("SELECT COUNT(*) FROM phase5_part4_transaction_probe"))
    assert count == 0


def test_postgresql_unit_of_work_commits_staged_changes(postgres_session: Session) -> None:
    uow = SqlAlchemyUnitOfWork(postgres_session)
    postgres_session.execute(
        text("INSERT INTO phase5_part4_transaction_probe (id, note) VALUES (2, 'commit-me')")
    )

    uow.commit()

    note = postgres_session.scalar(
        text("SELECT note FROM phase5_part4_transaction_probe WHERE id = 2")
    )
    assert note == "commit-me"
