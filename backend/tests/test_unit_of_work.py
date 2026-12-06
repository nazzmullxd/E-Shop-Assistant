from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from sqlalchemy.exc import IntegrityError

from app.db.unit_of_work import SqlAlchemyUnitOfWork


def test_unit_of_work_repositories_share_same_session() -> None:
    session = MagicMock()
    uow = SqlAlchemyUnitOfWork(session)

    assert uow.products.session is session
    assert uow.categories.session is session
    assert uow.users.session is session
    assert uow.orders.session is session
    assert uow.inventory_writes.session is session
    assert uow.inventory_allocations.session is session
    assert uow.email_outbox.session is session


def test_unit_of_work_commit_commits_once() -> None:
    session = MagicMock()
    uow = SqlAlchemyUnitOfWork(session)

    uow.commit()

    session.commit.assert_called_once_with()
    session.rollback.assert_not_called()
    assert uow.committed is True


def test_unit_of_work_commit_rolls_back_on_database_error() -> None:
    session = MagicMock()
    session.commit.side_effect = IntegrityError("INSERT", {}, RuntimeError("duplicate"))
    uow = SqlAlchemyUnitOfWork(session)

    with pytest.raises(IntegrityError):
        uow.commit()

    session.rollback.assert_called_once_with()
    assert uow.committed is False


def test_unit_of_work_context_rolls_back_when_not_committed() -> None:
    session = MagicMock()

    with SqlAlchemyUnitOfWork(session):
        pass

    session.rollback.assert_called_once_with()
    session.commit.assert_not_called()


def test_unit_of_work_context_rolls_back_after_exception() -> None:
    session = MagicMock()

    with pytest.raises(RuntimeError):
        with SqlAlchemyUnitOfWork(session):
            raise RuntimeError("abort transaction")

    session.rollback.assert_called_once_with()


def test_unit_of_work_context_keeps_explicit_commit() -> None:
    session = MagicMock()

    with SqlAlchemyUnitOfWork(session) as uow:
        uow.commit()

    session.commit.assert_called_once_with()
    session.rollback.assert_not_called()
