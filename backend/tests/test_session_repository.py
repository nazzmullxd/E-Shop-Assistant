from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.dialects import postgresql

from app.repositories.identity import UserSessionRepository


class CapturingSession:
    def __init__(self) -> None:
        self.statement = None

    def execute(self, statement):  # noqa: ANN001, ANN201
        self.statement = statement
        return type(
            "QueryResult",
            (),
            {"rowcount": 3, "one_or_none": lambda self: None},
        )()


def test_access_context_query_matches_user_and_session() -> None:
    session = CapturingSession()
    repository = UserSessionRepository(session)  # type: ignore[arg-type]

    repository.get_access_context(user_id=12, session_id=81)

    sql = str(session.statement.compile(dialect=postgresql.dialect()))
    assert "FROM user_sessions JOIN users" in sql
    assert "user_sessions.id" in sql
    assert "user_sessions.user_id" in sql
    assert "users.id" in sql


def test_revoke_all_query_is_scoped_to_one_user_and_active_sessions() -> None:
    session = CapturingSession()
    repository = UserSessionRepository(session)  # type: ignore[arg-type]
    revoked_at = datetime.now(UTC)

    count = repository.revoke_all_active_for_user(user_id=12, revoked_at=revoked_at)

    sql = str(session.statement.compile(dialect=postgresql.dialect()))
    assert sql.startswith("UPDATE user_sessions SET revoked_at=")
    assert "user_sessions.user_id" in sql
    assert "user_sessions.revoked_at IS NULL" in sql
    assert count == 3
