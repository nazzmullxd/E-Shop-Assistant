from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from pydantic import SecretStr
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import OperationalError

from app.core.config import Settings
from app.services.errors import RateLimitExceededError
from app.services.rate_limiting import RateLimitRule, RateLimitService


class FakeResult:
    def __init__(self, *, hit_count: int, window_started_at: datetime) -> None:
        self.row = SimpleNamespace(
            hit_count=hit_count,
            window_started_at=window_started_at,
            database_now=datetime.now(UTC),
        )

    def one(self):
        return self.row


class FakeSession:
    def __init__(self, counts: list[int] | None = None, *, fail: bool = False) -> None:
        self.counts = list(counts or [])
        self.fail = fail
        self.statements = []
        self.commits = 0
        self.rollbacks = 0

    def execute(self, statement):  # type: ignore[no-untyped-def]
        self.statements.append(statement)
        if self.fail:
            raise OperationalError("rate limit upsert", {}, RuntimeError("database unavailable"))
        count = self.counts.pop(0) if self.counts else 1
        return FakeResult(
            hit_count=count,
            window_started_at=datetime.now(UTC) - timedelta(seconds=10),
        )

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1


def make_settings(*, enabled: bool = True) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        rate_limit_enabled=enabled,
        rate_limit_hmac_secret=SecretStr("test-rate-limit-secret-at-least-32-bytes"),
    )


def test_subject_digest_is_stable_and_does_not_contain_raw_subject() -> None:
    service = RateLimitService(session=FakeSession(), settings=make_settings())
    first = service.digest_subject(scope="auth.login.email", subject="person@example.com")
    second = service.digest_subject(scope="auth.login.email", subject="person@example.com")
    other_scope = service.digest_subject(scope="auth.register.email", subject="person@example.com")
    assert first == second
    assert first != other_scope
    assert len(first) == 64
    assert "person@example.com" not in first


def test_enforce_consumes_all_buckets_and_commits_once() -> None:
    session = FakeSession(counts=[2, 3])
    service = RateLimitService(session=session, settings=make_settings())
    service.enforce(
        [
            RateLimitRule("auth.login.ip", "127.0.0.1", 10, 900),
            RateLimitRule("auth.login.email", "person@example.com", 8, 900),
        ],
        request_id="req-test",
    )
    assert len(session.statements) == 2
    assert session.commits == 1
    assert session.rollbacks == 0


def test_enforce_raises_429_with_retry_after_when_a_bucket_is_exceeded() -> None:
    session = FakeSession(counts=[1, 4])
    service = RateLimitService(session=session, settings=make_settings())
    with pytest.raises(RateLimitExceededError) as captured:
        service.enforce(
            [
                RateLimitRule("auth.login.ip", "127.0.0.1", 10, 900),
                RateLimitRule("auth.login.email", "person@example.com", 3, 60),
            ]
        )
    assert captured.value.status_code == 429
    assert captured.value.code == "RATE_LIMIT_EXCEEDED"
    assert int(captured.value.headers["Retry-After"]) >= 1
    assert session.commits == 1


def test_disabled_rate_limiter_does_not_touch_database() -> None:
    session = FakeSession(fail=True)
    service = RateLimitService(session=session, settings=make_settings(enabled=False))
    service.enforce([RateLimitRule("auth.login.ip", "127.0.0.1", 1, 60)])
    assert session.statements == []
    assert session.commits == 0


def test_database_failure_rolls_back_and_fails_closed() -> None:
    session = FakeSession(fail=True)
    service = RateLimitService(session=session, settings=make_settings())
    with pytest.raises(OperationalError):
        service.enforce([RateLimitRule("auth.login.ip", "127.0.0.1", 1, 60)])
    assert session.rollbacks == 1
    assert session.commits == 0


def test_postgresql_upsert_uses_atomic_conflict_update() -> None:
    session = FakeSession(counts=[1])
    service = RateLimitService(session=session, settings=make_settings())
    service.enforce([RateLimitRule("auth.login.ip", "127.0.0.1", 5, 60)])
    compiled = str(session.statements[0].compile(dialect=postgresql.dialect()))
    assert "ON CONFLICT" in compiled
    assert "DO UPDATE" in compiled
    assert "clock_timestamp()" in compiled
    assert "auth_rate_limit_buckets" in compiled


def test_rate_limit_rule_rejects_invalid_policy() -> None:
    with pytest.raises(ValueError):
        RateLimitRule("", "127.0.0.1", 5, 60)
    with pytest.raises(ValueError):
        RateLimitRule("auth.login.ip", "127.0.0.1", 0, 60)


def test_rate_limit_error_preserves_retry_after_header() -> None:
    error = RateLimitExceededError(retry_after_seconds=37, scope="auth.login.ip")
    assert error.headers == {"Retry-After": "37"}
    assert error.details == {"retry_after_seconds": 37}
