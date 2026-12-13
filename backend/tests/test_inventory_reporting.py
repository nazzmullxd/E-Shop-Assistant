"""Phase 9.5 reporting: real read SQL, permissions, pagination, and no writes.

SQLite is an API/SQL contract fixture. PostgreSQL availability-view internals,
concurrent writes and migration deployment remain live acceptance gates.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from test_catalog_acceptance import SCHEMA

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.dependencies import get_unit_of_work
from app.security.tokens import TokenService

ROOT = "/api/v1/admin/inventory"

# Existing catalog acceptance fixture includes a stubbed availability projection;
# all inventory read tables are local disposable contract tables.
INVENTORY_DDL = """
CREATE TABLE inventory_batches (
 id INTEGER PRIMARY KEY, variant_id INTEGER NOT NULL,
 batch_code TEXT, received_quantity NUMERIC(12,3) NOT NULL,
 remaining_quantity NUMERIC(12,3) NOT NULL, received_at DATETIME NOT NULL,
 expiry_date DATE, status TEXT NOT NULL, supplier_reference TEXT,
 created_by INTEGER, created_at DATETIME NOT NULL
);
CREATE TABLE inventory_movements (
 id INTEGER PRIMARY KEY, variant_id INTEGER NOT NULL, batch_id INTEGER NOT NULL,
 movement_type TEXT NOT NULL, quantity_delta NUMERIC(12,3) NOT NULL,
 quantity_after NUMERIC(12,3) NOT NULL, reason TEXT,
 order_id INTEGER, order_item_id INTEGER, actor_user_id INTEGER,
 created_at DATETIME NOT NULL
);
CREATE TABLE inventory_reservations (
 id INTEGER PRIMARY KEY, order_item_id INTEGER NOT NULL, batch_id INTEGER NOT NULL,
 variant_id INTEGER NOT NULL, reserved_quantity NUMERIC(12,3) NOT NULL,
 status TEXT NOT NULL, expires_at DATETIME NOT NULL, closed_at DATETIME,
 created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL
);
"""


@pytest.fixture
def inv_stack(app, test_settings):
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    now = datetime.now(UTC)
    stamp = now.isoformat(sep=" ")
    future = (now + timedelta(hours=24)).isoformat(sep=" ")
    past = (date.today() - timedelta(days=4)).isoformat()
    soon = (date.today() + timedelta(days=8)).isoformat()
    with engine.begin() as conn:
        for definition in (SCHEMA + "\n" + INVENTORY_DDL).split(";"):
            if definition.strip():
                conn.exec_driver_sql(definition.strip())
        for user_id, role in [
            (11, "customer"),
            (22, "support"),
            (33, "inventory"),
            (44, "manager"),
            (55, "super_admin"),
            (66, "inventory"),
        ]:
            conn.exec_driver_sql(
                (
                    "INSERT INTO users (id,full_name,email,password_hash,role,"
                    "is_active,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)"
                ),
                (
                    user_id,
                    "Test User",
                    f"u{user_id}@test.example",
                    "hash",
                    role,
                    int(user_id != 66),
                    stamp,
                    stamp,
                ),
            )
            conn.exec_driver_sql(
                (
                    "INSERT INTO user_sessions (id,user_id,refresh_token_hash,expires_at,"
                    "last_used_at,created_at) VALUES (?,?,?,?,?,?)"
                ),
                (user_id + 100, user_id, "0" * 64, future, stamp, stamp),
            )
        conn.exec_driver_sql(
            "INSERT INTO products (id,name,slug,is_active) VALUES (1,?, ?,1)", ("Rice", "rice")
        )
        conn.exec_driver_sql(
            "INSERT INTO product_variants (id,product_id,variant_name,unit_code,price"
            ",is_active,reorder_level) VALUES (1,1,'1kg','kg',100,1,5)"
        )
        conn.exec_driver_sql(
            (
                "INSERT INTO variant_inventory_availability (variant_id,"
                "available_quantity,quarantined_quantity,"
                "expired_unreconciled_quantity,next_expiry_date) VALUES (1,3,2,4,?)"
            ),
            (soon,),
        )
        for item in [
            (1, "LOT-A", "available", 10, 6, soon),
            (2, "LOT-B", "quarantined", 3, 2, None),
            (3, "LOT-C", "available", 5, 4, past),
            (4, "LOT-D", "closed", 2, 1, None),
        ]:
            bid, code, status, received, remaining, exp = item
            conn.exec_driver_sql(
                (
                    "INSERT INTO inventory_batches (id,variant_id,batch_code,"
                    "received_quantity,remaining_quantity,received_at,expiry_date,"
                    "status,created_at) VALUES (?,1,?,?,?,?,?,?,?)"
                ),
                (bid, code, received, remaining, stamp, exp, status, stamp),
            )
        for mid, bid, delta, balance in [
            (1, 1, 10, 10),
            (2, 1, -4, 6),
            (3, 2, 3, 3),
            (4, 3, 5, 5),
            (5, 4, 2, 2),
        ]:
            conn.exec_driver_sql(
                (
                    "INSERT INTO inventory_movements (id,variant_id,batch_id,"
                    "movement_type,quantity_delta,quantity_after,created_at) VALUES "
                    "(?,?,?,?,?,?,?)"
                ),
                (mid, 1, bid, "adjustment_out" if delta < 0 else "receipt", delta, balance, stamp),
            )
        conn.exec_driver_sql(
            (
                "INSERT INTO inventory_reservations (id,order_item_id,batch_id,variant_id"
                ",reserved_quantity,status,expires_at,created_at,updated_at) VALUES "
                "(1,1,1,1,7,'reserved',?,?,?)"
            ),
            (future, stamp, stamp),
        )
        conn.exec_driver_sql(
            (
                "INSERT INTO inventory_reservations (id,order_item_id,batch_id,variant_id"
                ",reserved_quantity,status,expires_at,created_at,updated_at) VALUES "
                "(2,2,2,1,1,'reserved',?,?,?)"
            ),
            ((now - timedelta(days=2)).isoformat(sep=" "), stamp, stamp),
        )

    def override():
        with Session(engine, expire_on_commit=False) as session:
            yield SqlAlchemyUnitOfWork(session)

    app.dependency_overrides[get_unit_of_work] = override
    tok = TokenService(test_settings)
    tokens = {
        uid: {
            "Authorization": "Bearer "
            + tok.issue_access_token(user_id=uid, role=role, session_id=uid + 100).token
        }
        for uid, role in [
            (11, "customer"),
            (22, "support"),
            (33, "inventory"),
            (44, "manager"),
            (55, "super_admin"),
            (66, "inventory"),
        ]
    }
    try:
        with TestClient(app) as client:
            yield client, engine, tokens
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def request(stack, who, route, **kwargs):
    client, _, headers = stack
    return client.get(ROOT + route, headers=headers.get(who, {}) if who else {}, **kwargs)


def valid(resp):
    assert resp.status_code == 200, (resp.status_code, resp.text)
    assert resp.headers["cache-control"] == "private, no-store"
    assert resp.headers["pragma"] == "no-cache"
    return resp.json()


def test_batches_detail_and_availability(inv_stack):
    page = valid(
        request(
            inv_stack,
            33,
            "/variants/1/batches",
            params={"status": "available", "page": 1, "per_page": 1},
        )
    )
    assert page["pagination"]["total_items"] == 2
    assert len(page["data"]) == 1
    assert valid(request(inv_stack, 33, "/batches/1"))["data"]["batch_code"] == "LOT-A"
    assert (
        valid(request(inv_stack, 33, "/variants/1/availability"))["data"]["available_quantity"]
        == "3.000"
    )
    assert request(inv_stack, 33, "/variants/99/availability").status_code == 404
    assert request(inv_stack, 33, "/batches/999").status_code == 404


def test_movement_filters_validation_and_pagination(inv_stack):
    response = valid(
        request(inv_stack, 33, "/movements", params={"batch_id": 1, "per_page": 1, "page": 2})
    )
    assert response["pagination"]["total_items"] == 2
    assert response["data"][0]["batch_id"] == 1
    assert (
        valid(request(inv_stack, 44, "/movements", params={"movement_type": "receipt"}))[
            "pagination"
        ]["total_items"]
        == 4
    )
    assert (
        request(
            inv_stack, 33, "/movements", params={"from_date": "2027-02-04", "to_date": "2026-02-04"}
        ).status_code
        == 422
    )
    assert request(inv_stack, 33, "/movements", params={"per_page": 101}).status_code == 422
    assert (
        valid(request(inv_stack, 33, "/movements", params={"to_date": "9999-12-31"}))["pagination"][
            "total_items"
        ]
        == 5
    )


def test_alerts_and_reconciliation_find_broken_balances(inv_stack):
    records = valid(request(inv_stack, 33, "/alerts"))
    assert records["pagination"]["total_items"] == 4
    assert {v["kind"] for v in records["data"]} == {
        "low_stock",
        "expiring",
        "expired",
        "quarantined",
    }
    assert (
        valid(request(inv_stack, 33, "/alerts", params={"kind": "quarantined"}))["pagination"][
            "total_items"
        ]
        == 1
    )
    assert (
        valid(request(inv_stack, 33, "/alerts", params={"variant_id": 1}))["pagination"][
            "total_items"
        ]
        == 4
    )
    rec = valid(request(inv_stack, 33, "/reconciliation"))
    by_id = {item["batch_id"]: item["issues"] for item in rec["data"]}
    assert "over_reserved" in by_id[1]
    assert "ledger_balance_mismatch" in by_id[2]
    assert "stale_reservation" in by_id[2]
    assert "available_but_expired" in by_id[3]
    assert "closed_with_stock" in by_id[4]


def test_guards_and_privacy(inv_stack):
    for endpoint in [
        "/alerts",
        "/reconciliation",
        "/movements",
        "/variants/1/batches",
        "/batches/1",
        "/variants/1/availability",
    ]:
        assert request(inv_stack, None, endpoint).status_code == 401
        assert request(inv_stack, 11, endpoint).status_code == 403
        assert request(inv_stack, 22, endpoint).status_code == 403
        assert request(inv_stack, 66, endpoint).status_code == 401
    _, engine, _ = inv_stack
    with engine.connect() as c:
        before = c.exec_driver_sql("SELECT COUNT(*) FROM inventory_movements").scalar_one()
    valid(request(inv_stack, 44, "/reconciliation"))
    with engine.connect() as c:
        after = c.exec_driver_sql("SELECT COUNT(*) FROM inventory_movements").scalar_one()
    assert before == after == 5


@pytest.mark.parametrize(
    "path",
    [
        "/alerts?days_ahead=366",
        "/alerts?kind=other",
        "/reconciliation?page=0",
        "/movements?batch_id=-2",
        "/variants/1/batches?status=other",
    ],
)
def test_filters_reject_invalid_queries(inv_stack, path):
    assert request(inv_stack, 33, path).status_code == 422


def test_missing_ledger_and_bounded_reporting_pages(inv_stack):
    _, engine, _ = inv_stack
    stamp = datetime.now(UTC).isoformat(sep=" ")
    with engine.begin() as conn:
        conn.exec_driver_sql(
            (
                "INSERT INTO inventory_batches (id,variant_id,batch_code,"
                "received_quantity,remaining_quantity,received_at,status,created_at) "
                "VALUES (5,1,'NO-LEDGER',4,4,?,'available',?)"
            ),
            (stamp, stamp),
        )
    result = valid(request(inv_stack, 33, "/reconciliation", params={"page": 1, "per_page": 100}))
    assert result["pagination"]["total_items"] == 5
    by_id = {item["batch_id"]: item for item in result["data"]}
    assert by_id[5]["issues"] == ["missing_ledger"]
    assert by_id[5]["last_quantity_after"] is None
    second = valid(request(inv_stack, 33, "/reconciliation", params={"page": 3, "per_page": 2}))
    assert len(second["data"]) == 1
    assert second["pagination"]["total_pages"] == 3
