"""Phase 8 M8 end-to-end API acceptance on a disposable SQLite contract schema.

This suite uses signed bearer tokens, persisted sessions, real ORM repositories,
real request/service/UOW boundaries and a private temporary image directory.
SQLite replaces PostgreSQL's *advisory lock function* with a no-op only for this
suite: it is NOT PostgreSQL locking, constraint, or migration acceptance.
"""

from __future__ import annotations

import io
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.dependencies import get_unit_of_work
from app.security.tokens import TokenService

SCHEMA = """
CREATE TABLE users (
 id INTEGER PRIMARY KEY, full_name VARCHAR(150) NOT NULL, username VARCHAR(100),
 email VARCHAR(254), phone VARCHAR(30), password_hash TEXT NOT NULL,
 role VARCHAR(20) NOT NULL, is_active BOOLEAN NOT NULL,
 email_verified_at DATETIME, phone_verified_at DATETIME,
 created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL
);
CREATE TABLE user_sessions (
 id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, refresh_token_hash CHAR(64) NOT NULL,
 expires_at DATETIME NOT NULL, revoked_at DATETIME, last_used_at DATETIME,
 user_agent TEXT, ip_address TEXT, created_at DATETIME NOT NULL
);
CREATE TABLE categories (
 id INTEGER PRIMARY KEY AUTOINCREMENT, parent_id INTEGER REFERENCES categories(id),
 name VARCHAR(120) NOT NULL, slug VARCHAR(140) NOT NULL UNIQUE,
 description TEXT, image_url TEXT, sort_order INTEGER NOT NULL DEFAULT 0,
 is_featured BOOLEAN NOT NULL DEFAULT 0, is_active BOOLEAN NOT NULL DEFAULT 0,
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE products (
 id INTEGER PRIMARY KEY AUTOINCREMENT, category_id INTEGER REFERENCES categories(id),
 name VARCHAR(180) NOT NULL, slug VARCHAR(200) NOT NULL UNIQUE,
 brand VARCHAR(120), description TEXT, ingredients TEXT, allergen_information TEXT,
 storage_instructions TEXT, is_perishable BOOLEAN NOT NULL DEFAULT 0,
 requires_expiry_tracking BOOLEAN NOT NULL DEFAULT 0,
 is_featured BOOLEAN NOT NULL DEFAULT 0, is_active BOOLEAN NOT NULL DEFAULT 0,
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE product_variants (
 id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER NOT NULL REFERENCES products(id),
 sku VARCHAR(80), barcode VARCHAR(80), variant_name VARCHAR(150) NOT NULL,
 unit_code VARCHAR(20) NOT NULL, package_content_quantity NUMERIC(12,3),
 package_content_unit_code VARCHAR(20), price NUMERIC(12,2) NOT NULL,
 compare_at_price NUMERIC(12,2), reorder_level NUMERIC(12,3) NOT NULL DEFAULT 0,
 allow_fractional_quantity BOOLEAN NOT NULL DEFAULT 0, is_default BOOLEAN NOT NULL DEFAULT 0,
 is_active BOOLEAN NOT NULL DEFAULT 0,
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX idx_test_variants_sku_lower ON product_variants(lower(trim(sku)))
 WHERE sku IS NOT NULL;
CREATE UNIQUE INDEX idx_test_variants_one_default ON product_variants(product_id)
 WHERE is_default = 1;
CREATE TABLE product_images (
 id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER NOT NULL REFERENCES products(id),
 storage_key TEXT NOT NULL, alt_text VARCHAR(255), sort_order INTEGER NOT NULL DEFAULT 0,
 is_primary BOOLEAN NOT NULL DEFAULT 0, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX idx_test_images_one_primary ON product_images(product_id) WHERE is_primary = 1;
CREATE TABLE variant_inventory_availability (
 variant_id INTEGER PRIMARY KEY, available_quantity NUMERIC(12,3) NOT NULL DEFAULT 0,
 quarantined_quantity NUMERIC(12,3) NOT NULL DEFAULT 0,
 expired_unreconciled_quantity NUMERIC(12,3) NOT NULL DEFAULT 0,
 next_expiry_date DATE
);
CREATE TABLE audit_logs (
 id INTEGER PRIMARY KEY AUTOINCREMENT, actor_user_id INTEGER,
 action VARCHAR(100) NOT NULL, entity_type VARCHAR(80) NOT NULL, entity_id VARCHAR(100),
 before_data TEXT, after_data TEXT, ip_address TEXT,
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""

ROOT = "/api/v1"
CAT = ROOT + "/admin/catalog/categories"
PROD = ROOT + "/admin/catalog/products"


def png(color: str = "#ff8800") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (12, 10), color).save(out, format="PNG")
    return out.getvalue()


@pytest.fixture
def catalog_stack(app, test_settings, tmp_path):
    test_settings.media_storage_root = tmp_path / "private-media"
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def sqlite_functions(connection, _):
        connection.create_function("pg_advisory_xact_lock", 2, lambda _a, _b: None)
        connection.create_function("btrim", 1, lambda value: value.strip() if value else value)

    now = datetime.now(UTC)
    expiry = (now + timedelta(days=1)).isoformat(sep=" ")
    stamp = now.isoformat(sep=" ")
    user_roles = {
        11: "customer",
        22: "support",
        33: "inventory",
        44: "manager",
        55: "super_admin",
        66: "manager",
    }
    with engine.begin() as conn:
        for ddl in SCHEMA.strip().split(";\n"):
            if ddl.strip():
                conn.exec_driver_sql(ddl.strip())
        for user_id, role in user_roles.items():
            conn.exec_driver_sql(
                (
                    "INSERT INTO users (id,full_name,email,password_hash,role,"
                    "is_active,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)"
                ),
                (
                    user_id,
                    f"Test {role}",
                    f"role{user_id}@example.com",
                    "secret-password-hash",
                    role,
                    0 if user_id == 66 else 1,
                    stamp,
                    stamp,
                ),
            )
            conn.exec_driver_sql(
                (
                    "INSERT INTO user_sessions (id,user_id,refresh_token_hash,expires_at,"
                    "last_used_at,created_at) VALUES (?,?,?,?,?,?)"
                ),
                (user_id + 100, user_id, f"{user_id:064d}", expiry, stamp, stamp),
            )

    def db_override():
        with Session(engine, expire_on_commit=False) as session:
            yield SqlAlchemyUnitOfWork(session)

    app.dependency_overrides[get_unit_of_work] = db_override
    tokens = TokenService(test_settings)
    headers = {
        user_id: {
            "Authorization": "Bearer "
            + tokens.issue_access_token(
                user_id=user_id,
                role=role,
                session_id=user_id + 100,
            ).token
        }
        for user_id, role in user_roles.items()
    }
    try:
        with TestClient(app) as client:
            yield client, engine, headers, tmp_path
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def call(stack, who: int | None, method: str, path: str, **kwargs):
    client, _engine, headers, _tmp = stack
    return client.request(method, path, headers=headers.get(who, {}) if who else {}, **kwargs)


def good(response, code: int):
    assert response.status_code == code, (response.status_code, response.text)
    return response


def category(stack, *, slug="pantry", active=False, parent_id=None):
    body = {"name": "Pantry", "slug": slug, "is_active": active}
    if parent_id:
        body["parent_id"] = parent_id
    return good(call(stack, 44, "POST", CAT, json=body), 201).json()["data"]["id"]


def product(stack, category_id=None, slug="basmati-rice"):
    return good(
        call(
            stack,
            44,
            "POST",
            PROD,
            json={
                "name": "Basmati Rice",
                "slug": slug,
                "category_id": category_id,
                "description": "Sensitive product editorial content",
            },
        ),
        201,
    ).json()["data"]["id"]


def variant(stack, product_id, sku="RICE-1", *, default=True, active=True, price="150.00"):
    return good(
        call(
            stack,
            44,
            "POST",
            f"{PROD}/{product_id}/variants",
            json={
                "sku": sku,
                "variant_name": "1 kg",
                "unit_code": "kg",
                "price": price,
                "is_default": default,
                "is_active": active,
            },
        ),
        201,
    ).json()["data"]["id"]


def publish(stack, product_id, enabled=True, who=44):
    return call(
        stack, who, "PATCH", f"{PROD}/{product_id}/availability", json={"is_active": enabled}
    )


def image(stack, product_id, *, color="#cc8833", primary=False):
    return good(
        call(
            stack,
            44,
            "POST",
            f"{PROD}/{product_id}/images",
            files={"file": ("rice.png", png(color), "image/png")},
            data={"alt_text": "Product photo", "is_primary": str(primary).lower()},
        ),
        201,
    ).json()["data"]["id"]


def query(engine, sql, args=()):
    with engine.connect() as conn:
        return conn.exec_driver_sql(sql, args).all()


def assert_private(result):
    assert result.headers.get("cache-control") == "private, no-store"
    assert result.headers.get("pragma") == "no-cache"


def test_full_draft_variant_category_publication_media_and_archive_lifecycle(catalog_stack):
    stack = catalog_stack
    c = category(stack)
    p = product(stack, c)
    v = variant(stack, p)
    first = image(stack, p)
    assert_private(good(call(stack, 44, "GET", f"{PROD}/{p}"), 200))
    assert good(call(stack, None, "GET", f"{ROOT}/products/basmati-rice"), 404)
    assert good(call(stack, None, "GET", f"{ROOT}/media/product-images/{first}"), 404)
    blocked = publish(stack, p)
    assert blocked.status_code == 409, blocked.text
    assert good(call(stack, 44, "PATCH", f"{CAT}/{c}", json={"is_active": True}), 200)
    assert good(publish(stack, p), 200)
    listing = good(call(stack, None, "GET", f"{ROOT}/products?q=Basmati"), 200)
    assert listing.json()["pagination"]["total_items"] == 1
    detail = good(call(stack, None, "GET", f"{ROOT}/products/basmati-rice"), 200)
    info = detail.json()["data"]
    assert info["variants"][0]["id"] == v
    assert info["images"][0]["url"] == f"{ROOT}/media/product-images/{first}"
    content = good(call(stack, None, "GET", f"{ROOT}/media/product-images/{first}"), 200)
    assert content.headers["content-type"] == "image/png"
    assert content.headers["x-content-type-options"] == "nosniff"
    assert content.content.startswith(b"\x89PNG")
    assert good(publish(stack, p, False), 200)
    assert good(call(stack, None, "GET", f"{ROOT}/products/basmati-rice"), 404)
    assert good(call(stack, None, "GET", f"{ROOT}/media/product-images/{first}"), 404)
    assert good(call(stack, 44, "GET", f"{PROD}/{p}/images/{first}/content"), 200)


def test_sku_conflicts_across_products_are_atomic_and_private(catalog_stack):
    stack = catalog_stack
    a, b = product(stack, slug="rice-a"), product(stack, slug="rice-b")
    variant(stack, a, "DUPLICATE-SKU")
    duplicate = call(
        stack,
        44,
        "POST",
        f"{PROD}/{b}/variants",
        json={"sku": "duplicate-sku", "variant_name": "1 kg", "unit_code": "kg", "price": "9.00"},
    )
    assert duplicate.status_code == 409
    assert_private(duplicate)
    assert query(stack[1], "SELECT COUNT(*) FROM product_variants")[0][0] == 1
    assert (
        query(stack[1], "SELECT COUNT(*) FROM audit_logs WHERE action='catalog.variant.created'")[
            0
        ][0]
        == 1
    )


def test_default_variant_promotion_and_published_invariant(catalog_stack):
    stack = catalog_stack
    p = product(stack)
    variant(stack, p)
    b = variant(stack, p, sku="RICE-2", default=False)
    good(publish(stack, p), 200)
    good(call(stack, 44, "PATCH", f"{PROD}/{p}/variants/{b}", json={"is_default": True}), 200)
    assert query(stack[1], "SELECT id FROM product_variants WHERE is_default=1") == [(b,)]
    failure = call(stack, 44, "PATCH", f"{PROD}/{p}/variants/{b}", json={"is_active": False})
    assert failure.status_code == 409
    assert query(
        stack[1], "SELECT id FROM product_variants WHERE is_default=1 AND is_active=1"
    ) == [(b,)]
    assert query(stack[1], "SELECT id, is_active FROM products WHERE id=?", (p,)) == [(p, 1)]


def test_primary_media_rotation_and_cross_product_isolation(catalog_stack):
    stack = catalog_stack
    a, b = product(stack, slug="rice-a"), product(stack, slug="rice-b")
    first = image(stack, a)
    other = image(stack, a, color="#333333", primary=True)
    assert query(stack[1], "SELECT id FROM product_images WHERE is_primary=1") == [(other,)]
    cross = call(stack, 44, "GET", f"{PROD}/{b}/images/{other}/content")
    assert cross.status_code == 404
    assert_private(cross)
    good(call(stack, 44, "DELETE", f"{PROD}/{a}/images/{other}"), 204)
    assert query(stack[1], "SELECT id FROM product_images WHERE is_primary=1") == [(first,)]
    assert query(stack[1], "SELECT COUNT(*) FROM product_images") == [(1,)]
    assert query(
        stack[1], "SELECT COUNT(*) FROM audit_logs WHERE action='catalog.product_image.deleted'"
    ) == [(1,)]
    assert len(list((stack[3] / "private-media" / "product-images").glob("*"))) == 1


@pytest.mark.parametrize(
    "who,can_categories,can_products,can_variants,can_publish,can_images",
    [
        (11, False, False, False, False, False),
        (22, False, False, False, False, False),
        (33, True, False, True, True, False),
        (44, True, True, True, True, True),
        (55, True, True, True, True, True),
        (66, False, False, False, False, False),  # inactive manager
    ],
)
def test_signed_token_authorization_matrix(
    catalog_stack,
    who,
    can_categories,
    can_products,
    can_variants,
    can_publish,
    can_images,
):
    stack = catalog_stack
    p = product(stack)
    results = [
        call(stack, who, "POST", CAT, json={"name": "New", "slug": f"new-{who}"}),
        call(stack, who, "POST", PROD, json={"name": "Rice", "slug": f"rice-{who}"}),
        call(
            stack,
            who,
            "POST",
            f"{PROD}/{p}/variants",
            json={
                "sku": f"SKU-{who}",
                "variant_name": "Piece",
                "unit_code": "piece",
                "price": "3.00",
            },
        ),
        publish(stack, p, False, who=who),
        call(
            stack,
            who,
            "POST",
            f"{PROD}/{p}/images",
            files={"file": ("rice.png", png(), "image/png")},
        ),
    ]
    for response, allowed in zip(
        results, (can_categories, can_products, can_variants, can_publish, can_images), strict=True
    ):
        assert response.status_code in ({200, 201} if allowed else {401, 403}), response.text
        if not allowed and response.status_code == 403:
            assert_private(response)


def test_unauthorized_and_revoked_sessions_never_modify_catalog(catalog_stack):
    stack = catalog_stack
    p = product(stack)
    before = query(stack[1], "SELECT COUNT(*) FROM audit_logs")[0][0]
    assert call(stack, None, "POST", CAT, json={"name": "No", "slug": "no"}).status_code == 401
    with stack[1].begin() as conn:
        conn.exec_driver_sql(
            "UPDATE user_sessions SET revoked_at=? WHERE user_id=44",
            (datetime.now(UTC).isoformat(sep=" "),),
        )
    assert call(stack, 44, "PATCH", f"{PROD}/{p}", json={"name": "Stolen"}).status_code == 401
    assert query(stack[1], "SELECT COUNT(*) FROM audit_logs")[0][0] == before
    assert query(stack[1], "SELECT name FROM products WHERE id=?", (p,)) == [("Basmati Rice",)]


def test_audit_trail_is_coupled_to_commits_and_excludes_sensitive_media_keys(catalog_stack):
    stack = catalog_stack
    c = category(stack)
    p = product(stack, c)
    vid = variant(stack, p)
    iid = image(stack, p)
    assert (
        call(stack, 44, "PATCH", f"{PROD}/{p}/variants/{vid}", json={"price": "-3.00"}).status_code
        == 422
    )
    assert (
        call(
            stack,
            44,
            "POST",
            f"{PROD}/{p}/images",
            files={"file": ("hack.png", b"not an image", "image/png")},
        ).status_code
        == 422
    )
    assert query(stack[1], "SELECT COUNT(*) FROM audit_logs")[0][0] == 4
    details = str(query(stack[1], "SELECT before_data,after_data FROM audit_logs"))
    stored_key = query(stack[1], "SELECT storage_key FROM product_images WHERE id=?", (iid,))[0][0]
    assert stored_key not in details
    assert "Sensitive product editorial content" not in details
    assert "secret-password-hash" not in details
    assert query(stack[1], "SELECT price FROM product_variants WHERE id=?", (vid,))[0][0] == 150


def test_duplicate_slug_and_archive_preconditions_preserve_consistent_state(catalog_stack):
    stack = catalog_stack
    c = category(stack)
    assert call(stack, 44, "POST", CAT, json={"name": "Again", "slug": "pantry"}).status_code == 409
    p = product(stack, c)
    assert (
        call(stack, 44, "POST", PROD, json={"name": "Again", "slug": "basmati-rice"}).status_code
        == 409
    )
    assert publish(stack, p).status_code == 409
    assert query(stack[1], "SELECT is_active FROM products WHERE id=?", (p,)) == [(0,)]
    assert query(stack[1], "SELECT COUNT(*) FROM categories") == [(1,)]
    assert query(stack[1], "SELECT COUNT(*) FROM products") == [(1,)]


def test_public_category_and_draft_filtering(catalog_stack):
    stack = catalog_stack
    c = category(stack)
    p = product(stack, c)
    variant(stack, p)
    assert good(call(stack, None, "GET", f"{ROOT}/categories"), 200).json()["data"] == []
    assert good(call(stack, None, "GET", f"{ROOT}/categories/pantry"), 404)
    good(call(stack, 44, "PATCH", f"{CAT}/{c}", json={"is_active": True}), 200)
    cats = good(call(stack, None, "GET", f"{ROOT}/categories"), 200).json()["data"]
    assert cats[0]["product_count"] == 0
    good(publish(stack, p), 200)
    categories = good(call(stack, None, "GET", f"{ROOT}/categories"), 200)
    assert categories.json()["data"][0]["product_count"] == 1
    assert (
        good(call(stack, None, "GET", f"{ROOT}/categories/pantry"), 200).json()["data"][
            "product_count"
        ]
        == 1
    )
    assert (
        good(call(stack, None, "GET", f"{ROOT}/products?category=pantry"), 200).json()[
            "pagination"
        ]["total_items"]
        == 1
    )


@pytest.mark.parametrize(
    "who,expected_read",
    [
        (None, 401),
        (11, 403),
        (22, 200),
        (33, 200),
        (44, 200),
        (55, 200),
        (66, 401),
    ],
)
def test_admin_read_privacy_and_role_boundary(catalog_stack, who, expected_read):
    stack = catalog_stack
    p = product(stack)
    img = image(stack, p)
    for path in (
        CAT,
        PROD,
        f"{PROD}/{p}/variants",
        f"{PROD}/{p}/images",
        f"{PROD}/{p}/images/{img}/content",
    ):
        response = call(stack, who, "GET", path)
        assert response.status_code == expected_read, (path, who, response.text)
        assert_private(response)
        if response.status_code == 200 and path.endswith("/content"):
            assert response.headers["x-content-type-options"] == "nosniff"


def test_media_upload_audit_failure_rolls_back_database_and_stored_file(catalog_stack, monkeypatch):
    """Simulate a late in-transaction failure after the private file has been saved."""
    from app.repositories.audit import AuditLogRepository

    stack = catalog_stack
    p = product(stack)

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("injected audit-store failure")

    monkeypatch.setattr(AuditLogRepository, "add", fail_audit)
    with pytest.raises(RuntimeError, match="injected audit-store failure"):
        call(
            stack,
            44,
            "POST",
            f"{PROD}/{p}/images",
            files={"file": ("rice.png", png(), "image/png")},
        )
    assert query(stack[1], "SELECT COUNT(*) FROM product_images") == [(0,)]
    assert query(
        stack[1], "SELECT COUNT(*) FROM audit_logs WHERE action='catalog.product_image.created'"
    ) == [(0,)]
    assert not list((stack[3] / "private-media" / "product-images").glob("*"))


def test_category_creation_audit_failure_rolls_back_uncommitted_category(
    catalog_stack, monkeypatch
):
    from app.repositories.audit import AuditLogRepository

    stack = catalog_stack

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("injected audit-store failure")

    monkeypatch.setattr(AuditLogRepository, "add", fail_audit)
    with pytest.raises(RuntimeError, match="injected audit-store failure"):
        call(stack, 44, "POST", CAT, json={"name": "Disappearing", "slug": "uncommitted"})
    assert query(stack[1], "SELECT COUNT(*) FROM categories") == [(0,)]
    assert query(stack[1], "SELECT COUNT(*) FROM audit_logs") == [(0,)]


def test_role_change_invalidates_existing_signed_token(catalog_stack):
    stack = catalog_stack
    p = product(stack)
    with stack[1].begin() as conn:
        conn.exec_driver_sql("UPDATE users SET role='support' WHERE id=44")
    blocked = call(stack, 44, "PATCH", f"{PROD}/{p}", json={"name": "Unapproved"})
    assert blocked.status_code == 401
    assert query(stack[1], "SELECT name FROM products WHERE id=?", (p,)) == [("Basmati Rice",)]


def test_media_public_response_never_exposes_object_keys(catalog_stack):
    stack = catalog_stack
    p = product(stack)
    variant(stack, p)
    iid = image(stack, p)
    good(publish(stack, p), 200)
    details = good(call(stack, None, "GET", f"{ROOT}/products/basmati-rice"), 200).text
    key = query(stack[1], "SELECT storage_key FROM product_images WHERE id=?", (iid,))[0][0]
    assert key not in details
    assert "password_hash" not in details
    assert "refresh_token_hash" not in details
    assert f"{ROOT}/media/product-images/{iid}" in details
    assert (
        good(call(stack, None, "GET", f"{ROOT}/media/product-images/{iid}"), 200).headers[
            "cache-control"
        ]
        == "no-store"
    )


def test_public_openapi_image_contract_does_not_advertise_private_storage_key(app):
    schemas = app.openapi()["components"]["schemas"]
    assert "storage_key" not in schemas["ProductImageRead"]["properties"]
    assert "url" in schemas["ProductImageRead"]["properties"]
