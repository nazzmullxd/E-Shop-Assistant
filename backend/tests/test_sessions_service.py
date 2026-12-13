from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app.config import Settings
from app.errors import AuthenticationRequiredError
from app.security.tokens import TokenService, hash_refresh_token
from app.services.sessions import SessionService


class FakeUserSessionRepository:
    def __init__(self, session=None, user=None, revoke_count: int = 0) -> None:  # noqa: ANN001
        self.session = session
        self.user = user
        self.revoke_count = revoke_count
        self.lookup: list[dict] = []
        self.by_hash: dict[str, object] = {}
        self.by_id: dict[int, object] = {}

    def get_access_context(self, *, user_id: int, session_id: int):
        self.lookup.append({"user_id": user_id, "session_id": session_id})
        if (
            self.session
            and self.user
            and self.session.id == session_id
            and self.session.user_id == user_id
        ):
            return self.session, self.user
        return None

    def get_by_token_hash_for_update(self, token_hash: str):
        return self.by_hash.get(token_hash)

    def get_by_id_for_update(self, session_id: int):
        return self.by_id.get(session_id)

    def revoke_all_active_for_user(self, *, user_id: int, revoked_at: datetime) -> int:
        self.last_revoke_all = {"user_id": user_id, "revoked_at": revoked_at}
        return self.revoke_count


class FakeHistoryRepository:
    def __init__(self) -> None:
        self.by_hash: dict[str, object] = {}

    def get_by_hash_for_update(self, token_hash: str):
        return self.by_hash.get(token_hash)


class FakeUow:
    def __init__(self, session=None, user=None, revoke_count: int = 0) -> None:  # noqa: ANN001
        self.user_sessions = FakeUserSessionRepository(session, user, revoke_count)
        self.session_refresh_tokens = FakeHistoryRepository()
        self.commit_calls = 0
        self.rollback_calls = 0
        self._committed = False

    @property
    def committed(self) -> bool:
        return self._committed

    def commit(self) -> None:
        self.commit_calls += 1
        self._committed = True

    def rollback(self) -> None:
        self.rollback_calls += 1
        self._committed = False


def _token_service() -> TokenService:
    settings = Settings(
        _env_file=None,
        app_env="test",
        auth_jwt_secret_key=SecretStr("test-only-secret-key-with-at-least-32-bytes"),
    )
    return TokenService(settings)


def _service_fixture(
    *, active: bool = True, role: str = "customer", revoked: bool = False, expired: bool = False
):
    now = datetime.now(UTC)
    user = SimpleNamespace(id=12, role=role, is_active=active)
    session = SimpleNamespace(
        id=81,
        user_id=12,
        revoked_at=now if revoked else None,
        expires_at=now - timedelta(seconds=1) if expired else now + timedelta(days=10),
        refresh_token_hash=None,
    )
    uow = FakeUow(session, user)
    tokens = _token_service()
    issued = tokens.issue_access_token(user_id=12, role="customer", session_id=81)
    service = SessionService(uow=uow, tokens=tokens)  # type: ignore[arg-type]
    return now, user, session, uow, issued, service


def test_access_authentication_requires_live_session_and_returns_principal() -> None:
    now, user, session, uow, issued, service = _service_fixture()

    principal = service.authenticate_access_token(encoded_token=issued.token, now=now)

    assert principal.user is user
    assert principal.session is session
    assert principal.claims.user_id == user.id
    assert principal.claims.session_id == session.id
    assert uow.user_sessions.lookup == [{"user_id": 12, "session_id": 81}]
    assert uow.commit_calls == 0


def test_access_authentication_rejects_revoked_session() -> None:
    now, _, _, _, issued, service = _service_fixture(revoked=True)
    with pytest.raises(AuthenticationRequiredError):
        service.authenticate_access_token(encoded_token=issued.token, now=now)


def test_access_authentication_revokes_expired_persisted_session() -> None:
    now, _, session, uow, issued, service = _service_fixture(expired=True)
    with pytest.raises(AuthenticationRequiredError):
        service.authenticate_access_token(encoded_token=issued.token, now=now)
    assert session.revoked_at == now
    assert uow.commit_calls == 1


def test_access_authentication_revokes_session_for_inactive_account() -> None:
    now, _, session, uow, issued, service = _service_fixture(active=False)
    with pytest.raises(AuthenticationRequiredError):
        service.authenticate_access_token(encoded_token=issued.token, now=now)
    assert session.revoked_at == now
    assert uow.commit_calls == 1


def test_access_authentication_rejects_stale_role_snapshot() -> None:
    now, _, session, uow, issued, service = _service_fixture(role="manager")
    with pytest.raises(AuthenticationRequiredError):
        service.authenticate_access_token(encoded_token=issued.token, now=now)
    assert session.revoked_at is None
    assert uow.commit_calls == 0


def test_access_authentication_rejects_unknown_or_malformed_token() -> None:
    _, _, _, _, _, service = _service_fixture()
    with pytest.raises(AuthenticationRequiredError):
        service.authenticate_access_token(encoded_token="not-a-jwt")


def test_logout_revokes_current_session_using_refresh_cookie() -> None:
    now = datetime.now(UTC)
    raw = "rt_logout_current_session_" + "x" * 48
    digest = hash_refresh_token(raw)
    session = SimpleNamespace(id=81, user_id=12, revoked_at=None)
    uow = FakeUow()
    uow.user_sessions.by_hash[digest] = session
    service = SessionService(uow=uow, tokens=_token_service())  # type: ignore[arg-type]

    result = service.logout_by_refresh_token(raw_refresh_token=raw, now=now)

    assert result.revoked_count == 1
    assert session.revoked_at == now
    assert uow.commit_calls == 1
    assert uow.rollback_calls == 0


def test_logout_can_revoke_session_using_consumed_token_history_after_rotation() -> None:
    now = datetime.now(UTC)
    raw = "rt_logout_consumed_token_" + "x" * 48
    digest = hash_refresh_token(raw)
    session = SimpleNamespace(id=81, user_id=12, revoked_at=None)
    history = SimpleNamespace(
        session_id=81, token_hash=digest, consumed_at=now, expires_at=now + timedelta(days=10)
    )
    uow = FakeUow()
    uow.session_refresh_tokens.by_hash[digest] = history
    uow.user_sessions.by_id[81] = session
    service = SessionService(uow=uow, tokens=_token_service())  # type: ignore[arg-type]

    result = service.logout_by_refresh_token(raw_refresh_token=raw, now=now)

    assert result.revoked_count == 1
    assert session.revoked_at == now
    assert uow.commit_calls == 1


def test_logout_with_missing_or_malformed_cookie_is_safe_noop() -> None:
    uow = FakeUow()
    service = SessionService(uow=uow, tokens=_token_service())  # type: ignore[arg-type]
    result = service.logout_by_refresh_token(raw_refresh_token=None)
    assert result.revoked_count == 0
    assert uow.commit_calls == 0
    assert uow.rollback_calls == 1


def test_logout_all_revokes_all_active_user_sessions_in_one_commit() -> None:
    now = datetime.now(UTC)
    uow = FakeUow(revoke_count=4)
    service = SessionService(uow=uow, tokens=_token_service())  # type: ignore[arg-type]

    result = service.logout_all_sessions(user_id=12, now=now)

    assert result.revoked_count == 4
    assert uow.user_sessions.last_revoke_all == {"user_id": 12, "revoked_at": now}
    assert uow.commit_calls == 1
    assert uow.rollback_calls == 0


def test_logout_all_rolls_back_on_repository_failure() -> None:
    class FailingRepository(FakeUserSessionRepository):
        def revoke_all_active_for_user(self, *, user_id: int, revoked_at: datetime) -> int:
            raise RuntimeError("database operation failed")

    uow = FakeUow()
    uow.user_sessions = FailingRepository()
    service = SessionService(uow=uow, tokens=_token_service())  # type: ignore[arg-type]
    with pytest.raises(RuntimeError):
        service.logout_all_sessions(user_id=12)
    assert uow.commit_calls == 0
    assert uow.rollback_calls == 1


def test_logout_does_not_revoke_session_from_expired_historical_token() -> None:
    now = datetime.now(UTC)
    raw = "rt_expired_historical_token_" + "x" * 40
    digest = hash_refresh_token(raw)
    session = SimpleNamespace(id=81, user_id=12, revoked_at=None)
    history = SimpleNamespace(
        session_id=81,
        token_hash=digest,
        consumed_at=now - timedelta(days=40),
        expires_at=now - timedelta(seconds=1),
    )
    uow = FakeUow()
    uow.session_refresh_tokens.by_hash[digest] = history
    uow.user_sessions.by_id[81] = session
    service = SessionService(uow=uow, tokens=_token_service())  # type: ignore[arg-type]

    result = service.logout_by_refresh_token(raw_refresh_token=raw, now=now)

    assert result.revoked_count == 0
    assert session.revoked_at is None
    assert uow.commit_calls == 0
    assert uow.rollback_calls == 1


def test_access_authentication_rejects_token_for_different_user_or_session() -> None:
    now, _, _, _, _, service = _service_fixture()
    # A valid JWT can still be rejected when its subject/session pair is not
    # present together in the persisted database relationship.
    token = service.tokens.issue_access_token(user_id=99, role="customer", session_id=81)
    with pytest.raises(AuthenticationRequiredError):
        service.authenticate_access_token(encoded_token=token.token, now=now)


def test_access_authentication_rejects_expired_jwt_even_when_session_is_active() -> None:
    now, _, _, _, _, service = _service_fixture()
    expired = service.tokens.issue_access_token(
        user_id=12,
        role="customer",
        session_id=81,
        now=now - timedelta(minutes=30),
    )
    with pytest.raises(AuthenticationRequiredError):
        service.authenticate_access_token(encoded_token=expired.token, now=now)


def test_logout_rolls_back_when_session_repository_fails() -> None:
    class FailingSessionRepository(FakeUserSessionRepository):
        def get_by_token_hash_for_update(self, token_hash: str):
            raise RuntimeError("database unavailable")

    now = datetime.now(UTC)
    raw = "rt_logout_database_error_" + "x" * 40
    uow = FakeUow()
    uow.user_sessions = FailingSessionRepository()
    service = SessionService(uow=uow, tokens=_token_service())  # type: ignore[arg-type]
    with pytest.raises(RuntimeError):
        service.logout_by_refresh_token(raw_refresh_token=raw, now=now)
    assert uow.commit_calls == 0
    assert uow.rollback_calls == 1
