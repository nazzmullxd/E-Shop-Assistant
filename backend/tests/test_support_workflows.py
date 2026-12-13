"""Support API privacy and transaction regression on the existing SQLite fixture."""

import pytest
from sqlalchemy import event
from test_catalog_acceptance import assert_private, call
from test_catalog_acceptance import catalog_stack as catalog_stack

SUPPORT_SCHEMA = """
CREATE TABLE support_tickets (
 id INTEGER PRIMARY KEY, ticket_number TEXT NOT NULL UNIQUE, customer_id INTEGER NOT NULL,
 order_id INTEGER, assigned_to INTEGER, subject TEXT NOT NULL, status TEXT NOT NULL,
 priority TEXT NOT NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, resolved_at DATETIME
);
CREATE TABLE ticket_messages (
 id INTEGER PRIMARY KEY, ticket_id INTEGER NOT NULL, sender_user_id INTEGER,
 visibility TEXT NOT NULL, body TEXT NOT NULL,
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE ticket_events (
 id INTEGER PRIMARY KEY, ticket_id INTEGER NOT NULL, event_type TEXT NOT NULL,
 actor_user_id INTEGER, old_value JSON, new_value JSON,
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE knowledge_articles (
 id INTEGER PRIMARY KEY, slug TEXT NOT NULL UNIQUE, title TEXT NOT NULL, category TEXT NOT NULL,
 content TEXT NOT NULL, is_published BOOLEAN NOT NULL, published_at DATETIME, updated_by INTEGER,
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at DATETIME NOT NULL
);
"""


@pytest.fixture
def support_stack(catalog_stack):
    with catalog_stack[1].begin() as connection:
        for statement in SUPPORT_SCHEMA.split(";"):
            if statement.strip():
                connection.exec_driver_sql(statement)
    return catalog_stack


def create(stack):
    response = call(
        stack,
        11,
        "POST",
        "/api/v1/customers/me/support",
        json={"subject": "Delivery question", "message": "Please help with my delivery."},
    )
    assert response.status_code == 201, response.text
    assert_private(response)
    return response.json()["ticket"]["id"]


def test_support_request_reply_status_and_internal_note_privacy(support_stack):
    ticket = create(support_stack)
    customer = f"/api/v1/customers/me/support/{ticket}"
    staff = f"/api/v1/admin/support/{ticket}"
    internal = call(
        support_stack,
        44,
        "POST",
        staff + "/messages",
        json={"message": "Private fulfilment investigation", "internal": True},
    )
    assert internal.status_code == 200, internal.text
    public = call(
        support_stack,
        44,
        "POST",
        staff + "/messages",
        json={"message": "We are checking your request."},
    )
    assert public.status_code == 200, public.text
    detail = call(support_stack, 11, "GET", customer).json()
    assert detail["total_messages"] == 2
    assert all(not message["internal"] for message in detail["messages"])
    assert "Private fulfilment" not in str(detail)
    assert call(support_stack, 44, "PATCH", staff, json={"status": "resolved"}).status_code == 200
    reopened = call(
        support_stack, 11, "POST", customer + "/messages", json={"message": "I still need help."}
    )
    assert reopened.json()["ticket"]["status"] == "open"
    assert call(support_stack, 44, "PATCH", staff, json={"status": "closed"}).status_code == 200
    assert (
        call(
            support_stack, 11, "POST", customer + "/messages", json={"message": "Follow up"}
        ).status_code
        == 409
    )


def test_support_ownership_permissions_and_payload_restrictions(support_stack):
    ticket = create(support_stack)
    customer = f"/api/v1/customers/me/support/{ticket}"
    with support_stack[1].begin() as connection:
        connection.exec_driver_sql(
            "UPDATE support_tickets SET customer_id=999 WHERE id=?", (ticket,)
        )
    assert call(support_stack, 11, "GET", customer).status_code == 404
    assert (
        call(
            support_stack, 11, "POST", customer + "/messages", json={"message": "Test reply"}
        ).status_code
        == 404
    )
    assert call(support_stack, 11, "GET", "/api/v1/admin/support").status_code == 403
    assert call(support_stack, 33, "GET", "/api/v1/admin/support").status_code == 403
    assert call(support_stack, None, "GET", "/api/v1/admin/support").status_code == 401
    assert_private(call(support_stack, 11, "GET", "/api/v1/admin/support"))
    bad = call(
        support_stack,
        11,
        "POST",
        "/api/v1/customers/me/support",
        json={"subject": "Test subject", "message": "Message", "customer_id": 999},
    )
    assert bad.status_code == 422
    bad = call(
        support_stack,
        11,
        "POST",
        customer + "/messages",
        json={"message": "Message", "internal": True},
    )
    assert bad.status_code == 422


def test_support_creation_rolls_back_when_event_write_fails(support_stack):
    engine = support_stack[1]

    def fail_event(_connection, _cursor, statement, _parameters, _context, _executemany):
        if statement.lstrip().upper().startswith("INSERT INTO TICKET_EVENTS"):
            raise RuntimeError("Simulated event failure")

    event.listen(engine, "before_cursor_execute", fail_event)
    try:
        with pytest.raises(RuntimeError, match="Simulated event failure"):
            create(support_stack)
    finally:
        event.remove(engine, "before_cursor_execute", fail_event)
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT COUNT(*) FROM support_tickets").scalar() == 0
        assert connection.exec_driver_sql("SELECT COUNT(*) FROM ticket_messages").scalar() == 0


def test_help_publication_and_duplicate_slug_are_transactional(support_stack):
    path = "/api/v1/admin/knowledge"
    payload = {
        "slug": "delivery-policy",
        "title": "Delivery policy",
        "category": "Delivery",
        "content": "Delivery is available inside the configured service zones.",
        "is_published": False,
    }
    response = call(support_stack, 44, "POST", path, json=payload)
    assert response.status_code == 201, response.text
    article = response.json()
    assert not article["is_published"]
    assert call(support_stack, 44, "POST", path, json=payload).status_code == 409
    published = call(
        support_stack,
        44,
        "PUT",
        path + "/" + str(article["id"]),
        json={**payload, "is_published": True},
    )
    assert published.status_code == 200, published.text
    assert published.json()["is_published"]
    assert call(support_stack, 11, "GET", path).status_code == 403
    assert call(support_stack, 22, "GET", path).status_code == 403
    page = call(support_stack, 44, "GET", path).json()
    assert page["total"] == 1
    assert_private(published)
