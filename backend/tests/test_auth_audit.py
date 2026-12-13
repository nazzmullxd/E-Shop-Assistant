from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

from sqlalchemy.dialects import postgresql

from app.models.audit import AuditLog
from app.repositories.audit import AuditLogRepository
from app.services.auth_audit import (
    add_auth_audit_event,
    classify_client,
    mask_ip_address,
    public_auth_metadata,
)


class FakeAuditRepository:
    def __init__(self) -> None:
        self.items: list[AuditLog] = []

    def add(self, event: AuditLog) -> AuditLog:
        self.items.append(event)
        return event


class FakeUow:
    def __init__(self) -> None:
        self.audit_logs = FakeAuditRepository()


def test_auth_audit_stores_only_allowlisted_metadata_and_coarse_client_details() -> None:
    uow = FakeUow()
    assert add_auth_audit_event(
        uow,
        action="auth.login.succeeded",
        actor_user_id=21,
        session_id=91,
        ip_address="192.0.2.123",
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64) AppleWebKit/537.36 Chrome/130.0 Safari/537.36"
        ),
        metadata={
            "outcome": "success",
            "role": "customer",
            "email": "private@example.com",
            "password": "must-not-be-stored",
            "token": "secret-token",
            "request_id": "request-123",
        },
    )

    event = uow.audit_logs.items[0]
    assert event.action == "auth.login.succeeded"
    assert event.entity_type == "authentication"
    assert event.entity_id == "91"
    assert event.actor_user_id == 21
    assert str(event.ip_address) == "192.0.2.123"
    assert event.after_data == {
        "outcome": "success",
        "role": "customer",
        "request_id": "request-123",
        "client": {"browser": "Chrome", "platform": "Windows", "device_type": "desktop"},
    }
    serialized = str(event.after_data)
    assert "private@example.com" not in serialized
    assert "must-not-be-stored" not in serialized
    assert "secret-token" not in serialized
    assert "Mozilla/5.0" not in serialized


def test_auth_audit_rejects_non_auth_action_namespace() -> None:
    uow = FakeUow()
    try:
        add_auth_audit_event(uow, action="staff.created")
    except ValueError as exc:
        assert "auth.*" in str(exc)
    else:
        raise AssertionError("Non-authentication audit actions must be rejected.")
    assert not uow.audit_logs.items


def test_client_classifier_returns_coarse_browser_platform_and_device() -> None:
    assert classify_client("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) AppleWebKit Safari/605.1") == {
        "browser": "Safari",
        "platform": "iOS",
        "device_type": "mobile",
    }
    assert classify_client(None) == {
        "browser": "Unknown",
        "platform": "Unknown",
        "device_type": "unknown",
    }


def test_ip_masking_hides_host_bits_for_ipv4_and_ipv6() -> None:
    assert mask_ip_address("192.0.2.123") == "192.0.2.0/24"
    assert mask_ip_address("2001:db8:abcd:1234::1") == "2001:db8:abcd::/48"
    assert mask_ip_address("not-an-ip") is None
    assert mask_ip_address(None) is None


def test_audit_repository_filters_only_authentication_events_and_paginates() -> None:
    class Result:
        def all(self):
            return []

    class CapturingSession:
        def __init__(self) -> None:
            self.statements = []

        def scalar(self, statement):  # noqa: ANN001
            self.statements.append(statement)
            return 0

        def scalars(self, statement):  # noqa: ANN001
            self.statements.append(statement)
            return Result()

    session = CapturingSession()
    repo = AuditLogRepository(session)  # type: ignore[arg-type]
    from_date = datetime(2026, 11, 1, tzinfo=UTC)
    to_date = datetime(2026, 11, 18, tzinfo=UTC)
    items, total = repo.list_authentication_events(
        offset=25,
        limit=25,
        action="auth.login.failed",
        actor_user_id=7,
        from_date=from_date,
        to_date=to_date,
    )

    assert items == []
    assert total == 0
    compiled = str(session.statements[-1].compile(dialect=postgresql.dialect()))
    assert "audit_logs.entity_type =" in compiled
    assert "audit_logs.action LIKE" in compiled
    assert "audit_logs.actor_user_id =" in compiled
    assert "LIMIT" in compiled
    assert "OFFSET" in compiled


def test_session_repository_queries_are_account_scoped_and_locked() -> None:
    from app.repositories.identity import UserSessionRepository

    class CapturingSession:
        def __init__(self) -> None:
            self.statement = None

        def scalar(self, statement):  # noqa: ANN001
            self.statement = statement
            return None

        def execute(self, statement):  # noqa: ANN001
            self.statement = statement
            return SimpleNamespace(rowcount=0)

    session = CapturingSession()
    repo = UserSessionRepository(session)  # type: ignore[arg-type]
    repo.get_owned_by_id_for_update(user_id=12, session_id=99)
    sql = str(session.statement.compile(dialect=postgresql.dialect()))
    assert "FOR UPDATE" in sql
    assert "user_sessions.user_id" in sql
    assert "user_sessions.id" in sql

    repo.revoke_other_active_for_user(
        user_id=12,
        current_session_id=99,
        revoked_at=datetime.now(UTC),
    )
    sql = str(session.statement.compile(dialect=postgresql.dialect()))
    assert "user_sessions.user_id" in sql
    assert "user_sessions.id !=" in sql
    assert "user_sessions.expires_at" in sql


def test_public_auth_metadata_filters_legacy_or_malformed_sensitive_fields() -> None:
    result = public_auth_metadata(
        {
            "outcome": "success",
            "email": "private@example.com",
            "token": "raw-token",
            "password": "raw-password",
            "client": {
                "browser": "Chrome",
                "platform": "Windows",
                "device_type": "desktop",
                "raw_user_agent": "private fingerprint",
            },
        }
    )
    assert result == {
        "outcome": "success",
        "client": {"browser": "Chrome", "platform": "Windows", "device_type": "desktop"},
    }
