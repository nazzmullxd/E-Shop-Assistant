from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.security.tokens import IssuedAccessToken, IssuedRefreshToken, hash_refresh_token
from app.services.errors import InvalidRefreshTokenError
from app.services.authentication import RefreshService


class FakeSessionRepository:
    def __init__(self, session) -> None:  # noqa: ANN001
        self.session = session

    def get_by_token_hash_for_update(self, token_hash: str):  # noqa: ANN201
        if self.session and self.session.refresh_token_hash == token_hash:
            return self.session
        return None

    def get_by_id_for_update(self, session_id: int):  # noqa: ANN201
        if self.session and self.session.id == session_id:
            return self.session
        return None


class FakeHistoryRepository:
    def __init__(self, records: list) -> None:  # noqa: ANN001
        self.records = records
        self.added: list = []

    def get_by_hash_for_update(self, token_hash: str):  # noqa: ANN201
        for record in self.records + self.added:
            if record.token_hash == token_hash:
                return record
        return None

    def add(self, entity):  # noqa: ANN001, ANN201
        self.added.append(entity)
        return entity


class FakeUserRepository:
    def __init__(self, user) -> None:  # noqa: ANN001
        self.user = user

    def get_active_by_id(self, user_id: int):  # noqa: ANN201
        if self.user and self.user.id == user_id and self.user.is_active:
            return self.user
        return None


class FakeUnitOfWork:
    def __init__(self, session, history: list, user) -> None:  # noqa: ANN001
        self.user_sessions = FakeSessionRepository(session)
        self.session_refresh_tokens = FakeHistoryRepository(history)
        self.users = FakeUserRepository(user)
        self.commit_calls = 0
        self.rollback_calls = 0
        self.flush_calls = 0
        self._committed = False

    @property
    def committed(self) -> bool:
        return self._committed

    def flush(self) -> None:
        self.flush_calls += 1

    def commit(self) -> None:
        self.commit_calls += 1
        self._committed = True

    def rollback(self) -> None:
        self.rollback_calls += 1
        self._committed = False


class FakeTokenService:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.refresh_calls = 0
        self.access_calls: list[dict] = []

    def generate_refresh_token(self, *, now: datetime):  # noqa: ANN201
        if self.fail:
            raise RuntimeError("token generation failed")
        self.refresh_calls += 1
        raw = f"rt_replacement_token_{self.refresh_calls}_" + "x" * 40
        return IssuedRefreshToken(
            token=raw,
            token_hash=hash_refresh_token(raw),
            expires_at=now + timedelta(days=30),
        )

    def issue_access_token(self, **kwargs):  # noqa: ANN201
        self.access_calls.append(kwargs)
        return IssuedAccessToken(
            token="new-access-token",
            token_type="bearer",
            expires_in=900,
            expires_at=kwargs["now"] + timedelta(minutes=15),
        )


def make_fixture(*, expired: bool = False, active: bool = True, history_present: bool = True):
    now = datetime.now(UTC)
    old_raw = "rt_original_token_" + "a" * 48
    old_hash = hash_refresh_token(old_raw)
    session = SimpleNamespace(
        id=81,
        user_id=12,
        refresh_token_hash=old_hash,
        expires_at=now - timedelta(seconds=1) if expired else now + timedelta(days=30),
        revoked_at=None,
        last_used_at=None,
    )
    user = SimpleNamespace(id=12, role="customer", is_active=active)
    history = []
    if history_present:
        history.append(
            SimpleNamespace(
                id=1,
                session_id=81,
                token_hash=old_hash,
                expires_at=session.expires_at,
                consumed_at=None,
            )
        )
    uow = FakeUnitOfWork(session, history, user)
    tokens = FakeTokenService()
    service = RefreshService(uow=uow, tokens=tokens)  # type: ignore[arg-type]
    return now, old_raw, old_hash, session, user, history, uow, tokens, service


def test_refresh_rotates_hash_and_creates_append_only_history() -> None:
    now, old_raw, old_hash, session, user, history, uow, tokens, service = make_fixture()

    result = service.refresh(raw_refresh_token=old_raw, now=now)

    assert result.user is user
    assert result.access_token.token == "new-access-token"
    assert result.refresh_token.token != old_raw
    assert result.refresh_token.token_hash != old_hash
    assert session.refresh_token_hash == result.refresh_token.token_hash
    assert session.last_used_at == now
    assert history[0].consumed_at == now
    assert len(uow.session_refresh_tokens.added) == 1
    assert uow.session_refresh_tokens.added[0].token_hash == result.refresh_token.token_hash
    assert uow.session_refresh_tokens.added[0].session_id == session.id
    assert uow.commit_calls == 1
    assert uow.rollback_calls == 0
    assert uow.flush_calls == 1
    assert tokens.access_calls[0]["session_id"] == session.id


def test_replayed_consumed_token_revokes_owning_session() -> None:
    now, old_raw, old_hash, session, user, history, uow, tokens, _ = make_fixture()
    session.refresh_token_hash = hash_refresh_token("rt_new_current_token_" + "b" * 40)
    history[0].consumed_at = now - timedelta(minutes=1)
    service = RefreshService(uow=uow, tokens=tokens)  # type: ignore[arg-type]

    with pytest.raises(InvalidRefreshTokenError):
        service.refresh(raw_refresh_token=old_raw, now=now)

    assert session.revoked_at == now
    assert uow.commit_calls == 1
    assert uow.rollback_calls == 0


def test_unknown_refresh_token_is_rejected_without_writing() -> None:
    now, _, _, session, user, history, uow, tokens, service = make_fixture()

    with pytest.raises(InvalidRefreshTokenError):
        service.refresh(raw_refresh_token="rt_unknown_token_" + "z" * 48, now=now)

    assert uow.commit_calls == 0
    assert uow.rollback_calls == 1
    assert session.revoked_at is None


def test_expired_session_is_revoked() -> None:
    now, old_raw, _, session, user, history, uow, tokens, service = make_fixture(expired=True)

    with pytest.raises(InvalidRefreshTokenError):
        service.refresh(raw_refresh_token=old_raw, now=now)

    assert session.revoked_at == now
    assert uow.commit_calls == 1


def test_inactive_user_session_is_revoked() -> None:
    now, old_raw, _, session, user, history, uow, tokens, _ = make_fixture(active=False)
    service = RefreshService(uow=uow, tokens=tokens)  # type: ignore[arg-type]

    with pytest.raises(InvalidRefreshTokenError):
        service.refresh(raw_refresh_token=old_raw, now=now)

    assert session.revoked_at == now
    assert uow.commit_calls == 1


def test_missing_history_record_fails_closed_and_revokes_session() -> None:
    now, old_raw, _, session, user, history, uow, tokens, _ = make_fixture(history_present=False)
    service = RefreshService(uow=uow, tokens=tokens)  # type: ignore[arg-type]

    with pytest.raises(InvalidRefreshTokenError):
        service.refresh(raw_refresh_token=old_raw, now=now)

    assert session.revoked_at == now
    assert uow.commit_calls == 1


def test_refresh_rolls_back_if_token_issuance_fails() -> None:
    now, old_raw, _, session, user, history, uow, tokens, _ = make_fixture()
    tokens.fail = True
    service = RefreshService(uow=uow, tokens=tokens)  # type: ignore[arg-type]

    with pytest.raises(RuntimeError, match="token generation failed"):
        service.refresh(raw_refresh_token=old_raw, now=now)

    assert uow.commit_calls == 0
    assert uow.rollback_calls == 1


def test_refresh_repository_lookups_use_postgresql_row_locks() -> None:
    from sqlalchemy.dialects import postgresql

    from app.repositories.identity import UserSessionRefreshTokenRepository, UserSessionRepository

    class CapturingSession:
        def __init__(self) -> None:
            self.statement = None

        def scalar(self, statement):  # noqa: ANN001, ANN201
            self.statement = statement
            return None

    session = CapturingSession()
    UserSessionRepository(session).get_by_token_hash_for_update("a" * 64)  # type: ignore[arg-type]
    session_sql = str(session.statement.compile(dialect=postgresql.dialect()))
    assert "FOR UPDATE" in session_sql

    UserSessionRefreshTokenRepository(session).get_by_hash_for_update("a" * 64)  # type: ignore[arg-type]
    history_sql = str(session.statement.compile(dialect=postgresql.dialect()))
    assert "FOR UPDATE" in history_sql


def test_expired_consumed_token_is_rejected_without_revoking_current_session() -> None:
    now, old_raw, _, session, user, history, uow, tokens, _ = make_fixture()
    session.refresh_token_hash = hash_refresh_token("rt_new_current_token_" + "b" * 40)
    history[0].consumed_at = now - timedelta(days=31)
    history[0].expires_at = now - timedelta(seconds=1)
    service = RefreshService(uow=uow, tokens=tokens)  # type: ignore[arg-type]

    with pytest.raises(InvalidRefreshTokenError):
        service.refresh(raw_refresh_token=old_raw, now=now)

    assert session.revoked_at is None
    assert uow.commit_calls == 0
    assert uow.rollback_calls == 1
