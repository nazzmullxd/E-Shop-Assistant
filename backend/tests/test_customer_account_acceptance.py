"""Phase 7 Part 8: multi-endpoint acceptance with real ORM repositories and JWT sessions.

This is a fast, isolated SQLite contract suite, NOT PostgreSQL lock/migration proof.
It creates a minimal disposable schema (no production data) and intentionally
exercises the real authentication/session, profile, address and coverage services.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.dependencies import (
    get_customer_email_change_service,
    get_rate_limit_service,
    get_unit_of_work,
)
from app.repositories.identity import UserRepository
from app.security.tokens import TokenService
from app.services.customer_profile import CustomerEmailChangeService

SCHEMA = """
CREATE TABLE users (
  id INTEGER PRIMARY KEY, full_name VARCHAR(150) NOT NULL,
  username VARCHAR(100), email VARCHAR(254), phone VARCHAR(30),
  password_hash TEXT NOT NULL, role VARCHAR(20) NOT NULL,
  is_active BOOLEAN NOT NULL, email_verified_at DATETIME,
  phone_verified_at DATETIME, created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL
);
CREATE TABLE user_sessions (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
  refresh_token_hash CHAR(64) NOT NULL, expires_at DATETIME NOT NULL,
  revoked_at DATETIME, last_used_at DATETIME, user_agent TEXT,
  ip_address TEXT, created_at DATETIME NOT NULL
);
CREATE TABLE customer_addresses (
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
  label VARCHAR(60), recipient_name VARCHAR(150) NOT NULL, phone VARCHAR(30) NOT NULL,
  address_line1 VARCHAR(255) NOT NULL, address_line2 VARCHAR(255),
  area VARCHAR(120), city VARCHAR(100) NOT NULL, postal_code VARCHAR(20),
  delivery_instructions TEXT, is_default BOOLEAN NOT NULL DEFAULT 0,
  created_at DATETIME NOT NULL DEFAULT (CURRENT_TIMESTAMP),
  updated_at DATETIME NOT NULL DEFAULT (CURRENT_TIMESTAMP)
);
CREATE UNIQUE INDEX uq_customer_addresses_one_default
  ON customer_addresses(user_id) WHERE is_default = 1;
CREATE TABLE delivery_zones (
  id INTEGER PRIMARY KEY, name VARCHAR(120) NOT NULL, code VARCHAR(40) NOT NULL,
  description TEXT, delivery_fee NUMERIC DEFAULT 0, free_delivery_threshold NUMERIC,
  minimum_order_amount NUMERIC DEFAULT 0, is_active BOOLEAN NOT NULL,
  created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL
);
CREATE TABLE delivery_zone_coverages (
  id INTEGER PRIMARY KEY, delivery_zone_id INTEGER NOT NULL REFERENCES delivery_zones(id),
  city_key VARCHAR(100) NOT NULL, area_key VARCHAR(120), postal_code_key VARCHAR(20),
  is_active BOOLEAN NOT NULL, created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL
);
CREATE TABLE customer_email_change_requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
  requested_email VARCHAR(254) NOT NULL, token_hash CHAR(64) NOT NULL UNIQUE,
  expires_at DATETIME NOT NULL, consumed_at DATETIME, revoked_at DATETIME,
  created_at DATETIME NOT NULL
);
CREATE TABLE email_verification_tokens (
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
  token_hash CHAR(64) NOT NULL UNIQUE, expires_at DATETIME NOT NULL,
  used_at DATETIME, created_at DATETIME NOT NULL
);
CREATE TABLE audit_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, actor_user_id INTEGER REFERENCES users(id),
  action VARCHAR(100) NOT NULL, entity_type VARCHAR(80) NOT NULL,
  entity_id VARCHAR(100), before_data TEXT, after_data TEXT, ip_address TEXT,
  created_at DATETIME NOT NULL DEFAULT (CURRENT_TIMESTAMP)
);
"""

ADDRESS = {
    "label": "Home",
    "recipient_name": "Amina Rahman",
    "phone": "+8801700000000",
    "address_line1": "42 Main Road",
    "area": "Dhanmondi",
    "city": "Dhaka",
    "postal_code": "1209",
}


@pytest.fixture
def stack(app, test_settings):
    """Provide actual signed tokens and sessions, without replacing the auth dependency."""
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def add_sqlite_btrim(dbapi_connection, _):
        dbapi_connection.create_function(
            "btrim", 1, lambda val: val.strip() if val is not None else None
        )

    now = datetime.now(UTC)
    expiration = (now + timedelta(days=1)).isoformat(sep=" ")
    stamp = now.isoformat(sep=" ")
    with engine.begin() as connection:
        for ddl in SCHEMA.strip().split(";\n"):
            if ddl.strip():
                connection.exec_driver_sql(ddl.strip())
        for user_id, name, role in [
            (101, "Amina Rahman", "customer"),
            (202, "Bashir Ahmed", "customer"),
            (303, "Staff Member", "manager"),
        ]:
            connection.exec_driver_sql(
                "INSERT INTO users (id, full_name, email, password_hash, role, is_active, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, 1, ?, ?)",
                (
                    user_id,
                    name,
                    f"user{user_id}@example.com",
                    "never-return-this-hash",
                    role,
                    stamp,
                    stamp,
                ),
            )
            connection.exec_driver_sql(
                "INSERT INTO user_sessions (id, user_id, refresh_token_hash, expires_at, "
                "last_used_at, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (user_id + 400, user_id, f"{user_id:064d}", expiration, stamp, stamp),
            )
        connection.exec_driver_sql(
            "INSERT INTO customer_addresses (id, user_id, label, recipient_name, phone, "
            "address_line1, area, city, postal_code, is_default, created_at, updated_at) "
            "VALUES (900, 202, 'Foreign', 'Bashir', '+8801700000001', "
            "'Unshared Street', 'Dhanmondi', 'Dhaka', '1209', 1, ?, ?)",
            (stamp, stamp),
        )
        connection.exec_driver_sql(
            "INSERT INTO delivery_zones (id, name, code, is_active, created_at, updated_at) "
            "VALUES (7, 'Dhaka Core', 'DHK-CORE', 1, ?, ?)",
            (stamp, stamp),
        )
        connection.exec_driver_sql(
            (
                "INSERT INTO delivery_zone_coverages (id, delivery_zone_id, city_key, "
                "area_key, postal_code_key, is_active, created_at, updated_at) VALUES "
                "(11, 7, 'dhaka', 'dhanmondi', '1209', 1, ?, ?)"
            ),
            (stamp, stamp),
        )

    def override_uow():
        with Session(engine, expire_on_commit=False) as session:
            yield SqlAlchemyUnitOfWork(session)

    app.dependency_overrides[get_unit_of_work] = override_uow
    tokens = TokenService(test_settings)
    headers = {
        user_id: {
            "Authorization": "Bearer "
            + tokens.issue_access_token(
                user_id=user_id,
                role="manager" if user_id == 303 else "customer",
                session_id=user_id + 400,
            ).token
        }
        for user_id in (101, 202, 303)
    }
    try:
        with TestClient(app) as client:
            yield client, engine, headers
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def request(client, headers, method, path, **kwargs):
    return client.request(method, f"/api/v1{path}", headers=headers, **kwargs)


def assert_private(response):
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["pragma"] == "no-cache"
    assert response.headers.get("x-request-id")


def test_real_signed_session_profile_address_lifecycle_and_coverage(stack):
    client, engine, headers = stack
    a, b = headers[101], headers[202]
    profile = request(client, a, "GET", "/customers/me")
    assert profile.status_code == 200 and profile.json()["data"]["id"] == 101
    assert_private(profile)
    assert "password_hash" not in str(profile.json())
    updated = request(client, a, "PATCH", "/customers/me", json={"full_name": "  Amina   K.  "})
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["full_name"] == "Amina K."
    assert_private(updated)

    first = request(client, a, "POST", "/customers/me/addresses", json=ADDRESS)
    assert first.status_code == 201, first.text
    first_id = first.json()["data"]["id"]
    assert first.json()["data"]["is_default"] is True
    assert first.headers["location"].endswith(f"/{first_id}")
    assert_private(first)

    second = request(
        client, a, "POST", "/customers/me/addresses", json={**ADDRESS, "label": "Office"}
    )
    assert second.status_code == 201, second.text
    second_id = second.json()["data"]["id"]
    assert second.json()["data"]["is_default"] is False

    selected = request(client, a, "PUT", f"/customers/me/addresses/{second_id}/default")
    assert selected.status_code == 200, selected.text
    assert selected.json()["data"]["is_default"] is True
    assert_private(selected)
    repeat = request(client, a, "PUT", f"/customers/me/addresses/{second_id}/default")
    assert repeat.status_code == 200

    address_list = request(client, a, "GET", "/customers/me/addresses")
    assert address_list.status_code == 200
    assert [row["id"] for row in address_list.json()["data"]] == [second_id, first_id]
    assert address_list.json()["pagination"]["total_items"] == 2
    assert_private(address_list)
    assert 900 not in [row["id"] for row in address_list.json()["data"]]

    draft = request(
        client,
        a,
        "POST",
        "/customers/me/addresses/serviceability",
        json={
            "city": " DHAKA ",
            "area": "Dhanmondi",
            "postal_code": "1209",
        },
    )
    assert draft.status_code == 200, draft.text
    assert draft.json()["data"]["delivery_zone"]["code"] == "DHK-CORE"
    saved = request(client, a, "GET", f"/customers/me/addresses/{first_id}/serviceability")
    assert saved.status_code == 200 and saved.json()["data"]["serviceable"] is True
    assert_private(saved)

    with engine.begin() as connection:
        connection.exec_driver_sql("UPDATE delivery_zone_coverages SET is_active = 0 WHERE id = 11")
    inactive = request(client, a, "GET", f"/customers/me/addresses/{first_id}/serviceability")
    assert inactive.status_code == 200
    assert inactive.json()["data"]["serviceable"] is False
    assert inactive.json()["data"]["reason"] == "COVERAGE_NOT_CONFIGURED"
    assert request(client, a, "GET", f"/customers/me/addresses/{first_id}").status_code == 200

    deleted = request(client, a, "DELETE", f"/customers/me/addresses/{second_id}")
    assert deleted.status_code == 204 and deleted.content == b""
    assert_private(deleted)
    fallback = request(client, a, "GET", f"/customers/me/addresses/{first_id}")
    assert fallback.json()["data"]["is_default"] is True
    assert request(client, b, "GET", f"/customers/me/addresses/{first_id}").status_code == 404

    with engine.connect() as connection:
        audits = (
            connection.execute(
                text("SELECT action FROM audit_logs WHERE actor_user_id = 101 ORDER BY id")
            )
            .scalars()
            .all()
        )
        assert audits.count("customer.address.default_selected") == 1
        assert "customer.profile.updated" in audits
        assert "customer.address.deleted" in audits
        assert (
            connection.scalar(text("SELECT COUNT(*) FROM customer_addresses WHERE user_id=202"))
            == 1
        )
        assert (
            connection.scalar(
                text("SELECT COUNT(*) FROM customer_addresses WHERE user_id=101 AND is_default=1")
            )
            == 1
        )


@pytest.mark.parametrize(
    "method,path,json_body",
    [
        ("GET", "/customers/me", None),
        ("PATCH", "/customers/me", {"full_name": "Intruder"}),
        (
            "POST",
            "/customers/me/email-change",
            {"new_email": "another@example.com", "current_password": "dummy"},
        ),
        ("POST", "/customers/me/email-change/verify", {"token": "x" * 64}),
        ("GET", "/customers/me/addresses", None),
        ("GET", "/customers/me/addresses/900", None),
        ("POST", "/customers/me/addresses", ADDRESS),
        ("PATCH", "/customers/me/addresses/900", {"label": "Changed"}),
        ("DELETE", "/customers/me/addresses/900", None),
        ("PUT", "/customers/me/addresses/900/default", None),
        ("POST", "/customers/me/addresses/serviceability", {"city": "Dhaka"}),
        ("GET", "/customers/me/addresses/900/serviceability", None),
    ],
)
def test_real_jwt_role_barrier_and_absent_auth_on_all_customer_routes(
    stack, method, path, json_body
):
    client, _, headers = stack
    options = {} if json_body is None else {"json": json_body}
    staff = request(client, headers[303], method, path, **options)
    assert staff.status_code == 403, staff.text
    assert_private(staff)
    absent = request(client, {}, method, path, **options)
    assert absent.status_code == 401, absent.text
    assert_private(absent)


@pytest.mark.parametrize(
    "method,path,json_body",
    [
        ("GET", "/customers/me/addresses/900", None),
        ("PATCH", "/customers/me/addresses/900", {"label": "Stolen"}),
        ("DELETE", "/customers/me/addresses/900", None),
        ("PUT", "/customers/me/addresses/900/default", None),
        ("GET", "/customers/me/addresses/900/serviceability", None),
    ],
)
def test_foreign_address_and_unknown_id_are_indistinguishable(stack, method, path, json_body):
    client, engine, headers = stack
    options = {} if json_body is None else {"json": json_body}
    foreign = request(client, headers[101], method, path, **options)
    missing = request(client, headers[101], method, path.replace("900", "999999"), **options)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json()["error"]["code"] == missing.json()["error"]["code"]
    assert foreign.json()["error"]["message"] == missing.json()["error"]["message"]
    assert_private(foreign)
    assert_private(missing)
    with engine.connect() as connection:
        assert (
            connection.scalar(text("SELECT label FROM customer_addresses WHERE id=900"))
            == "Foreign"
        )


@pytest.mark.parametrize(
    "path,method,body",
    [
        ("/customers/me", "PATCH", {"role": "manager"}),
        ("/customers/me/addresses", "POST", {**ADDRESS, "user_id": 202}),
        (
            "/customers/me/addresses/serviceability",
            "POST",
            {"city": "Dhaka", "delivery_zone_id": 7},
        ),
        ("/customers/me/addresses/900", "PATCH", {"is_default": True}),
    ],
)
def test_sensitive_fields_and_cross_customer_targets_rejected_early(stack, path, method, body):
    client, _, headers = stack
    result = request(client, headers[101], method, path, json=body)
    assert result.status_code == 422, result.text
    assert_private(result)
    assert "never-return-this-hash" not in result.text


def test_revoked_session_and_disabled_customer_cannot_access_account(stack):
    client, engine, headers = stack
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "UPDATE user_sessions SET revoked_at = ? WHERE id=501",
            (datetime.now(UTC).isoformat(sep=" "),),
        )
    assert request(client, headers[101], "GET", "/customers/me").status_code == 401
    with engine.begin() as connection:
        connection.exec_driver_sql("UPDATE user_sessions SET revoked_at = NULL WHERE id=501")
        connection.exec_driver_sql("UPDATE users SET is_active = 0 WHERE id=101")
    denied = request(client, headers[101], "GET", "/customers/me/addresses")
    assert denied.status_code == 401
    assert_private(denied)


def test_rollback_is_atomic_when_address_audit_write_fails(stack):
    client, engine, headers = stack
    first = request(client, headers[101], "POST", "/customers/me/addresses", json=ADDRESS)
    second = request(
        client, headers[101], "POST", "/customers/me/addresses", json={**ADDRESS, "label": "Work"}
    )
    assert first.status_code == second.status_code == 201
    first_id, second_id = first.json()["data"]["id"], second.json()["data"]["id"]
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TRIGGER fail_select_audit BEFORE INSERT ON audit_logs "
            "WHEN NEW.action = 'customer.address.default_selected' "
            "BEGIN SELECT RAISE(ABORT, 'sensitive internal trigger error'); END"
        )
    rejected = request(client, headers[101], "PUT", f"/customers/me/addresses/{second_id}/default")
    assert rejected.status_code == 409
    assert "sensitive internal trigger error" not in rejected.text
    assert_private(rejected)
    assert (
        request(client, headers[101], "GET", f"/customers/me/addresses/{first_id}").json()["data"][
            "is_default"
        ]
        is True
    )
    assert (
        request(client, headers[101], "GET", f"/customers/me/addresses/{second_id}").json()["data"][
            "is_default"
        ]
        is False
    )
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP TRIGGER fail_select_audit")
        connection.exec_driver_sql(
            "CREATE TRIGGER fail_delete_audit BEFORE INSERT ON audit_logs "
            "WHEN NEW.action = 'customer.address.deleted' "
            "BEGIN SELECT RAISE(ABORT, 'internal audit trigger error'); END"
        )
    not_deleted = request(client, headers[101], "DELETE", f"/customers/me/addresses/{first_id}")
    assert not_deleted.status_code == 409
    assert_private(not_deleted)
    assert (
        request(client, headers[101], "GET", f"/customers/me/addresses/{first_id}").status_code
        == 200
    )
    with engine.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT COUNT(*) FROM customer_addresses WHERE user_id=101 AND is_default=1")
            )
            == 1
        )


def test_cross_user_profile_query_does_not_resolve_caller_supplied_id(stack):
    client, _, headers = stack
    response = request(client, headers[101], "GET", "/customers/me?user_id=202")
    assert response.status_code == 200 and response.json()["data"]["id"] == 101
    assert "user202@example.com" not in response.text


def test_login_role_change_invalidates_signed_prior_role_snapshot(stack):
    client, engine, headers = stack
    with engine.begin() as connection:
        connection.exec_driver_sql("UPDATE users SET role = 'support' WHERE id = 101")
    denied = request(client, headers[101], "GET", "/customers/me")
    assert denied.status_code == 401
    assert_private(denied)


class _PasswordVerifier:
    """Simulated password checker; password hashing is separately tested in Phase 6."""

    def verify_and_update(self, supplied, stored):
        return SimpleNamespace(verified=supplied == "correct-password", replacement_hash=None)


class _CapturedOutbox:
    """Captures unencrypted one-time token before a fake SMTP submission."""

    def __init__(self):
        self.settings = SimpleNamespace(email_outbox_enabled=True, email_delivery_mode="smtp")
        self.queued = []

    def enqueue(self, uow, **kwargs):
        self.queued.append(kwargs)
        return object()


class _NoopRateLimiter:
    def enforce(self, rules, *, request_id=None):
        # PostgreSQL rate-limit behavior is covered by its dedicated tests.
        pass


def test_email_change_one_time_verification_session_revocation_and_owner_guard(stack, monkeypatch):
    """Run real email-change persistence with isolated advisory-lock, outbox and limiter stubs."""
    client, engine, headers = stack
    outbox = _CapturedOutbox()
    monkeypatch.setattr(UserRepository, "lock_email_address", lambda self, email: None)
    # SQLite discards tzinfo on ORM DATETIME round trips; PostgreSQL TIMESTAMPTZ
    # does not. Normalize the test clock only for the SQLite-backed email flow.
    monkeypatch.setattr(
        CustomerEmailChangeService,
        "_aware_now",
        staticmethod(lambda value: datetime.now(UTC).replace(tzinfo=None)),
    )

    # SQL-backed service, but intentionally bypass PG-only advisory locks and SMTP transport.
    def email_service(uow=Depends(get_unit_of_work)):
        return CustomerEmailChangeService(
            uow=uow,
            passwords=_PasswordVerifier(),
            email_outbox=outbox,
            token_ttl=timedelta(minutes=30),
        )

    client.app.dependency_overrides[get_customer_email_change_service] = email_service
    client.app.dependency_overrides[get_rate_limit_service] = lambda: _NoopRateLimiter()
    stamp = datetime.now(UTC).isoformat(sep=" ")
    expiry = (datetime.now(UTC) + timedelta(days=1)).isoformat(sep=" ")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            (
                "INSERT INTO user_sessions (id,user_id,refresh_token_hash,expires_at,"
                "last_used_at,created_at) VALUES (601,101,?, ?, ?, ?)"
            ),
            ("f" * 64, expiry, stamp, stamp),
        )

    bad_password = request(
        client,
        headers[101],
        "POST",
        "/customers/me/email-change",
        json={
            "new_email": "new-101@example.com",
            "current_password": "wrong-password",
        },
    )
    assert bad_password.status_code == 401, bad_password.text
    assert outbox.queued == []
    assert bad_password.headers["cache-control"] == "private, no-store"

    accepted = request(
        client,
        headers[101],
        "POST",
        "/customers/me/email-change",
        json={
            "new_email": "New-101@example.com",
            "current_password": "correct-password",
        },
    )
    assert accepted.status_code == 202, accepted.text
    assert accepted.headers["cache-control"] == "no-store"
    assert len(outbox.queued) == 1
    assert outbox.queued[0]["recipient"] == "new-101@example.com"
    raw_token = outbox.queued[0]["token"]
    assert len(raw_token) >= 32
    assert raw_token not in accepted.text
    with engine.connect() as connection:
        assert (
            connection.scalar(text("SELECT email FROM users WHERE id=101")) == "user101@example.com"
        )
        token_hash = connection.scalar(
            text("SELECT token_hash FROM customer_email_change_requests WHERE user_id=101")
        )
        assert token_hash != raw_token and len(token_hash) == 64

    other_customer = request(
        client, headers[202], "POST", "/customers/me/email-change/verify", json={"token": raw_token}
    )
    assert (
        other_customer.status_code == 400
        and other_customer.headers["cache-control"] == "private, no-store"
    )
    assert "new-101@example.com" not in other_customer.text

    completed = request(
        client, headers[101], "POST", "/customers/me/email-change/verify", json={"token": raw_token}
    )
    assert completed.status_code == 200, completed.text
    assert completed.headers["cache-control"] == "no-store"
    assert completed.json()["data"]["profile"]["email"] == "new-101@example.com"
    assert "password_hash" not in completed.text and raw_token not in completed.text
    assert outbox.queued[1]["recipient"] == "user101@example.com"
    assert outbox.queued[1]["template"] == "customer_email_changed"
    assert outbox.queued[1]["token"] is None
    with engine.connect() as connection:
        assert (
            connection.scalar(text("SELECT revoked_at FROM user_sessions WHERE id=601")) is not None
        )
        assert connection.scalar(text("SELECT revoked_at FROM user_sessions WHERE id=501")) is None
        assert (
            connection.scalar(
                text("SELECT consumed_at FROM customer_email_change_requests WHERE user_id=101")
            )
            is not None
        )
        assert (
            connection.scalar(text("SELECT email FROM users WHERE id=202")) == "user202@example.com"
        )

    reuse = request(
        client, headers[101], "POST", "/customers/me/email-change/verify", json={"token": raw_token}
    )
    assert reuse.status_code == 400 and raw_token not in reuse.text
    assert (
        request(client, headers[101], "GET", "/customers/me").json()["data"]["email"]
        == "new-101@example.com"
    )
