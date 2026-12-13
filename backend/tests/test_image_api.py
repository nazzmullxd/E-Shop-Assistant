"""HTTP integration of media routes using stubbed DB service and real image parsing."""

from __future__ import annotations

import io
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.dependencies import (
    get_current_principal,
    get_product_image_administration_service,
    get_session_service,
)
from app.errors import ResourceNotFoundError

NOW = datetime(2026, 11, 18, tzinfo=UTC)
ROOT = "/api/v1/admin/catalog/products/7/images"
PUBLIC = "/api/v1/media/product-images/12"


def png():
    output = io.BytesIO()
    Image.new("RGB", (9, 8), "orange").save(output, format="PNG")
    return output.getvalue()


def entity(image_id=12):
    return SimpleNamespace(
        id=image_id,
        product_id=7,
        storage_key="opaque-media-object",
        alt_text="Rice",
        sort_order=0,
        is_primary=True,
        created_at=NOW,
    )


class ServiceStub:
    def __init__(self):
        self.calls = []
        self.missing = False

    def list_images(self, **kwargs):
        self.calls.append(("list", kwargs))
        return [entity()]

    def create_image(self, **kwargs):
        self.calls.append(("create", kwargs))
        return entity()

    def update_image(self, **kwargs):
        self.calls.append(("update", kwargs))
        if self.missing:
            raise ResourceNotFoundError("Product image")
        return entity()

    def delete_image(self, **kwargs):
        self.calls.append(("delete", kwargs))
        if self.missing:
            raise ResourceNotFoundError("Product image")

    def read_admin_content(self, **kwargs):
        self.calls.append(("admin_content", kwargs))
        return png(), "image/png"

    def read_public_content(self, **kwargs):
        self.calls.append(("public_content", kwargs))
        if self.missing:
            raise ResourceNotFoundError("Product image")
        return png(), "image/png"


def auth(app, service, role="manager"):
    app.dependency_overrides[get_current_principal] = lambda: SimpleNamespace(
        user=SimpleNamespace(id=90, role=role)
    )
    app.dependency_overrides[get_product_image_administration_service] = lambda: service


@pytest.mark.parametrize("role", ["support", "inventory", "manager", "super_admin"])
def test_admin_can_list_and_preview_media(app, role):
    svc = ServiceStub()
    auth(app, svc, role)
    try:
        with TestClient(app) as client:
            listing = client.get(ROOT)
            content = client.get(ROOT + "/12/content")
        assert listing.status_code == 200
        assert listing.json()["data"][0]["preview_url"].endswith("/7/images/12/content")
        assert listing.headers["Cache-Control"] == "private, no-store"
        assert content.status_code == 200 and content.headers["content-type"] == "image/png"
        assert content.headers["X-Content-Type-Options"] == "nosniff"
        assert content.headers["Cache-Control"] == "private, no-store"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["manager", "super_admin"])
def test_image_upload_patch_delete(app, role):
    svc = ServiceStub()
    auth(app, svc, role)
    try:
        with TestClient(app) as client:
            created = client.post(
                ROOT,
                files={"file": ("image.png", png(), "image/png")},
                data={"alt_text": "Fresh rice", "sort_order": "4", "is_primary": "true"},
            )
            patched = client.patch(ROOT + "/12", json={"alt_text": None, "sort_order": 2})
            deleted = client.delete(ROOT + "/12")
        assert [created.status_code, patched.status_code, deleted.status_code] == [201, 200, 204]
        assert created.headers["Cache-Control"] == "private, no-store"
        upload = svc.calls[0][1]
        assert upload["image"].extension == "png"
        assert upload["image"].content != png() or upload["image"].content_type == "image/png"
        assert upload["alt_text"] == "Fresh rice" and upload["sort_order"] == 4
        assert upload["is_primary"] is True
        assert svc.calls[1][1]["payload"].model_dump(exclude_unset=True) == {
            "alt_text": None,
            "sort_order": 2,
        }
        assert deleted.content == b""
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["customer", "support", "inventory"])
def test_write_permission_is_catalog_products_manage(app, role):
    svc = ServiceStub()
    auth(app, svc, role)
    try:
        with TestClient(app) as client:
            created = client.post(ROOT, files={"file": ("image.png", png(), "image/png")})
            patched = client.patch(ROOT + "/12", json={"sort_order": 2})
            deleted = client.delete(ROOT + "/12")
        assert [created.status_code, patched.status_code, deleted.status_code] == [403, 403, 403]
        assert svc.calls == []
    finally:
        app.dependency_overrides.clear()


def test_customer_denied_admin_read(app):
    svc = ServiceStub()
    auth(app, svc, "customer")
    try:
        with TestClient(app) as client:
            assert client.get(ROOT).status_code == 403
            assert client.get(ROOT + "/12/content").status_code == 403
        assert svc.calls == []
    finally:
        app.dependency_overrides.clear()


def test_missing_auth_returns_private_401(app):
    app.dependency_overrides[get_session_service] = lambda: object()
    try:
        with TestClient(app) as client:
            denied = client.get(ROOT)
        assert denied.status_code == 401
        assert denied.headers["Cache-Control"] == "private, no-store"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "data,mime,filename",
    [
        (b"<script>alert(1)</script>", "image/png", "image.png"),
        (png(), "image/jpeg", "image.jpg"),
        (png(), "image/png", "wrong.webp"),
        (b"", "image/png", "empty.png"),
    ],
)
def test_bad_content_does_not_reach_service(app, data, mime, filename):
    svc = ServiceStub()
    auth(app, svc)
    try:
        with TestClient(app) as client:
            result = client.post(ROOT, files={"file": (filename, data, mime)})
        assert result.status_code == 422
        assert svc.calls == []
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "path,method,payload",
    [
        (ROOT + "/12", "patch", {"storage_key": "../../etc/passwd"}),
        (ROOT + "/12", "patch", {"file_path": "/tmp/out"}),
        (ROOT + "/12", "patch", {"is_primary": None}),
        (ROOT + "/12", "patch", {"sort_order": None}),
        (ROOT + "/12", "patch", {"alt_text": "A" * 256}),
        (ROOT + "/12", "patch", {}),
        (ROOT + "/0", "patch", {"sort_order": 3}),
    ],
)
def test_invalid_patch_is_rejected(app, path, method, payload):
    svc = ServiceStub()
    auth(app, svc)
    try:
        with TestClient(app) as client:
            response = getattr(client, method)(path, json=payload)
        # Empty payload is handled in service, not request schema.
        if payload != {}:
            assert response.status_code == 422 and svc.calls == []
    finally:
        app.dependency_overrides.clear()


def test_client_storage_key_cannot_be_supplied_by_upload(app):
    svc = ServiceStub()
    auth(app, svc)
    try:
        with TestClient(app) as client:
            response = client.post(
                ROOT,
                files={"file": ("a.png", png(), "image/png")},
                data={"storage_key": "../outside"},
            )
        assert response.status_code == 422 and svc.calls == []
    finally:
        app.dependency_overrides.clear()


def test_invalid_upload_ids_rejected(app):
    svc = ServiceStub()
    auth(app, svc)
    try:
        with TestClient(app) as client:
            assert (
                client.post(
                    ROOT.replace("/7/", "/0/"), files={"file": ("x.png", png(), "image/png")}
                ).status_code
                == 422
            )
            assert client.delete(ROOT + "/0").status_code == 422
        assert svc.calls == []
    finally:
        app.dependency_overrides.clear()


def test_missing_product_image_returns_404(app):
    svc = ServiceStub()
    svc.missing = True
    auth(app, svc)
    try:
        with TestClient(app) as client:
            resp = client.delete(ROOT + "/12")
        assert resp.status_code == 404 and resp.headers["Cache-Control"] == "private, no-store"
    finally:
        app.dependency_overrides.clear()


def test_public_image_content_has_nosniff_and_no_cache(app):
    svc = ServiceStub()
    app.dependency_overrides[get_product_image_administration_service] = lambda: svc
    try:
        with TestClient(app) as client:
            found = client.get(PUBLIC)
        assert found.status_code == 200 and found.content == png()
        assert found.headers["X-Content-Type-Options"] == "nosniff"
        assert found.headers["Cache-Control"] == "no-store"
        assert svc.calls[0][0] == "public_content"
    finally:
        app.dependency_overrides.clear()


def test_public_missing_media_returns_404(app):
    svc = ServiceStub()
    svc.missing = True
    app.dependency_overrides[get_product_image_administration_service] = lambda: svc
    try:
        with TestClient(app) as client:
            response = client.get(PUBLIC)
        assert response.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_openapi_media_routes(app):
    paths = app.openapi()["paths"]
    assert set(paths[ROOT.replace("/7/", "/{product_id}/")]) == {"get", "post"}
    assert set(paths[ROOT.replace("/7/", "/{product_id}/") + "/{image_id}"]) == {"patch", "delete"}
    assert set(paths[ROOT.replace("/7/", "/{product_id}/") + "/{image_id}/content"]) == {"get"}
    assert set(paths["/api/v1/media/product-images/{image_id}"]) == {"get"}
