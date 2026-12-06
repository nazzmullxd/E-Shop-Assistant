from __future__ import annotations

import pytest

import app.db.session as db_session


class TrackingSession:
    def __init__(self) -> None:
        self.rollback_count = 0
        self.close_count = 0

    def rollback(self) -> None:
        self.rollback_count += 1

    def close(self) -> None:
        self.close_count += 1


def test_request_session_rolls_back_and_closes_after_exception(monkeypatch) -> None:
    session = TrackingSession()
    monkeypatch.setattr(db_session, "get_session_factory", lambda: lambda: session)
    generator = db_session.get_db()

    assert next(generator) is session
    with pytest.raises(RuntimeError):
        generator.throw(RuntimeError("request failed"))

    assert session.rollback_count == 1
    assert session.close_count == 1
