"""Shared PostgreSQL fixed-window rate limiting with HMAC-only subjects."""

from __future__ import annotations

import hashlib
import hmac
import logging
from dataclasses import dataclass
from collections.abc import Iterable
from datetime import UTC, timedelta
from math import ceil

from sqlalchemy import case, func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.identity import AuthRateLimitBucket
from app.services.errors import RateLimitExceededError

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RateLimitRule:
    """One independent fixed-window limit for a pseudonymous subject."""

    scope: str
    subject: str
    limit: int
    window_seconds: int

    def __post_init__(self) -> None:
        if not self.scope or len(self.scope) > 80:
            raise ValueError("Rate-limit scope must contain 1–80 characters.")
        if not self.subject:
            raise ValueError("Rate-limit subject must not be empty.")
        if self.limit < 1 or self.window_seconds < 1:
            raise ValueError("Rate-limit count and window must be positive.")


@dataclass(frozen=True, slots=True)
class RateLimitOutcome:
    scope: str
    key_fingerprint: str
    hit_count: int
    limit: int
    retry_after_seconds: int

    @property
    def allowed(self) -> bool:
        return self.hit_count <= self.limit


class RateLimitService:
    """Apply atomic fixed-window counters shared by every API worker.

    The PostgreSQL upsert is the concurrency boundary. A successful request
    consumes every supplied bucket and commits the counters before the route's
    business operation begins. If the database is unavailable, the request
    fails closed rather than silently disabling abuse protection.
    """

    def __init__(self, *, session: Session | None, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    def digest_subject(self, *, scope: str, subject: str) -> str:
        secret = self.settings.rate_limit_hmac_secret.get_secret_value().encode("utf-8")
        message = f"{scope}\0{subject}".encode("utf-8")
        return hmac.new(secret, message, hashlib.sha256).hexdigest()

    def enforce(
        self,
        rules: Iterable[RateLimitRule],
        *,
        request_id: str | None = None,
    ) -> None:
        """Consume all rules; raise a safe 429 if any bucket exceeds its limit."""
        if not self.settings.rate_limit_enabled:
            return

        if self.session is None:
            raise RuntimeError("Rate limiting is enabled but no database session was provided.")

        outcomes: list[RateLimitOutcome] = []
        try:
            for rule in rules:
                outcomes.append(self._consume(rule))
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise

        exceeded = [outcome for outcome in outcomes if not outcome.allowed]
        if not exceeded:
            return

        selected = max(exceeded, key=lambda outcome: outcome.retry_after_seconds)
        logger.warning(
            "Authentication rate limit exceeded (scope=%s, subject_fingerprint=%s, "
            "hit_count=%s, limit=%s, retry_after=%s, request_id=%s)",
            selected.scope,
            selected.key_fingerprint,
            selected.hit_count,
            selected.limit,
            selected.retry_after_seconds,
            request_id,
        )
        raise RateLimitExceededError(
            retry_after_seconds=selected.retry_after_seconds,
            scope=selected.scope,
        )

    def _consume(self, rule: RateLimitRule) -> RateLimitOutcome:
        table = AuthRateLimitBucket.__table__
        digest = self.digest_subject(scope=rule.scope, subject=rule.subject)
        retention_seconds = max(rule.window_seconds * 2, 3600)
        interval = timedelta(seconds=rule.window_seconds)
        retention = timedelta(seconds=retention_seconds)
        database_now = func.clock_timestamp()
        expired = table.c.window_started_at <= database_now - interval

        statement = (
            pg_insert(table)
            .values(
                key_digest=digest,
                scope=rule.scope,
                hit_count=1,
                window_started_at=database_now,
                expires_at=database_now + retention,
            )
            .on_conflict_do_update(
                index_elements=[table.c.key_digest],
                set_={
                    "scope": rule.scope,
                    "hit_count": case(
                        (expired, 1), else_=table.c.hit_count + 1
                    ),
                    "window_started_at": case(
                        (expired, database_now), else_=table.c.window_started_at
                    ),
                    "expires_at": case(
                        (expired, database_now + retention), else_=table.c.expires_at
                    ),
                    "updated_at": database_now,
                },
            )
            .returning(
                table.c.hit_count,
                table.c.window_started_at,
                database_now.label("database_now"),
            )
        )
        row = self.session.execute(statement).one()
        window_started_at = row.window_started_at
        database_now_value = row.database_now
        if window_started_at.tzinfo is None:
            window_started_at = window_started_at.replace(tzinfo=UTC)
        if database_now_value.tzinfo is None:
            database_now_value = database_now_value.replace(tzinfo=UTC)
        deadline = window_started_at + interval
        retry_after = max(1, ceil((deadline - database_now_value).total_seconds()))
        return RateLimitOutcome(
            scope=rule.scope,
            key_fingerprint=digest[:12],
            hit_count=int(row.hit_count),
            limit=rule.limit,
            retry_after_seconds=retry_after,
        )
