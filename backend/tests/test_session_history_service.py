from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.security.tokens import TokenService
from app.services.errors import ResourceNotFoundError
from app.services.sessions import SessionService


class FakeAuditRepository:
    def __init__(self) -> None:
        self.items = []

    def add(self, item):  # noqa: ANN001
        self.items.append(item)
        return item


class FakeSessionRepository:
    def __init__(self) -> None:
        self.sessions = {}
        self.list_call = None
        self.revoke_others_call = None
        self.revoke_others_count = 0

    def list_for_user(self, **kwargs):  # noqa: ANN003
        self.list_call = kwargs
        return [self.sessions[81]], 1

    def get_owned_by_id_for_update(self, *, user_id: int, session_id: int):
        item = self.sessions.get(session_id)
        return item if item is not None and item.user_id == user_id else None

    def revoke_other_active_for_user(self, **kwargs):  # noqa: ANN003
        self.revoke_others_call = kwargs
        return self.revoke_others_count


class FakeUow:
    def __init__(self, session=None):  # noqa: ANN001
        self.user_sessions = FakeSessionRepository()
        self.audit_logs = FakeAuditRepository()
        if session is not None:
            self.user_sessions.sessions[session.id] = session
        self.commits = 0
        self.rollbacks = 0

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


@pytest.fixture
def session_fixture():
    now = datetime.now(UTC)
    session = SimpleNamespace(
        id=81,
        user_id=12,
        created_at=now - timedelta(days=3),
        last_used_at=now - timedelta(days=1),
        expires_at=now + timedelta(days=20),
        revoked_at=None,
        user_agent="Mozilla/5.0 Chrome/130.0 Windows NT 10.0",
        ip_address="192.0.2.123",
    )
    uow = FakeUow(session)
    tokens = TokenService(
        Settings(
            _env_file=None,
            app_env="test",
            auth_jwt_secret_key=SecretStr("test-only-secret-key-with-at-least-32-bytes"),
        )
    )
    return now, session, uow, SessionService(uow=uow, tokens=tokens)  # type: ignore[arg-type]


def test_session_history_is_scoped_to_the_requested_user(session_fixture):
    now, _, uow, service = session_fixture
    result = service.list_sessions(user_id=12, page=2, page_size=10, status_filter="revoked", now=now)
    assert result.total == 1
    assert result.items[0].id == 81
    assert result.page == 2
    assert uow.user_sessions.list_call["user_id"] == 12
    assert uow.user_sessions.list_call["status_filter"] == "revoked"
    assert uow.user_sessions.list_call["offset"] == 10


def test_revoke_session_records_audit_and_commits(session_fixture):
    now, session, uow, service = session_fixture
    result = service.revoke_session(
        user_id=12,
        session_id=81,
        ip_address="192.0.2.123",
        user_agent="Mozilla/5.0 Chrome/130.0 Windows NT 10.0",
        request_id="req-session-revoke",
        now=now,
    )
    assert result.revoked_count == 1
    assert session.revoked_at == now
    assert uow.commits == 1
    event = uow.audit_logs.items[0]
    assert event.action == "auth.session.revoked"
    assert event.actor_user_id == 12
    assert event.entity_id == "81"
    assert event.after_data["reason"] == "user_initiated"


def test_cannot_revoke_a_session_owned_by_another_account(session_fixture):
    _, _, uow, service = session_fixture
    with pytest.raises(ResourceNotFoundError):
        service.revoke_session(user_id=99, session_id=81)
    assert uow.commits == 0
    assert uow.rollbacks == 1
    assert not uow.audit_logs.items


def test_revoke_other_sessions_keeps_current_session_and_records_count(session_fixture):
    now, _, uow, service = session_fixture
    uow.user_sessions.revoke_others_count = 3
    result = service.revoke_other_sessions(
        user_id=12,
        current_session_id=81,
        now=now,
    )
    assert result.revoked_count == 3
    assert uow.user_sessions.revoke_others_call["current_session_id"] == 81
    assert uow.user_sessions.revoke_others_call["user_id"] == 12
    assert uow.commits == 1
    event = uow.audit_logs.items[0]
    assert event.action == "auth.sessions.other_sessions_revoked"
    assert event.after_data["revoked_session_count"] == 3


def test_access_validation_updates_last_used_at_only_after_five_minutes(session_fixture):
    now, session, uow, service = session_fixture
    user = SimpleNamespace(id=12, role="customer", is_active=True)
    uow.user_sessions.get_access_context = lambda **kwargs: (session, user)
    issued = service.tokens.issue_access_token(user_id=12, role="customer", session_id=81, now=now)
    principal = service.authenticate_access_token(encoded_token=issued.token, now=now)
    assert principal.session is session
    assert session.last_used_at == now
    assert uow.commits == 1


def test_access_validation_does_not_write_last_used_at_within_five_minutes(session_fixture):
    now, session, uow, service = session_fixture
    session.last_used_at = now - timedelta(minutes=2)
    user = SimpleNamespace(id=12, role="customer", is_active=True)
    uow.user_sessions.get_access_context = lambda **kwargs: (session, user)
    issued = service.tokens.issue_access_token(user_id=12, role="customer", session_id=81, now=now)
    service.authenticate_access_token(encoded_token=issued.token, now=now)
    assert session.last_used_at == now - timedelta(minutes=2)
    assert uow.commits == 0
