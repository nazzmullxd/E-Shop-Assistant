"""Image type/security checks, storage path restrictions and recovery worker."""

from __future__ import annotations

import io
import os
import time

import pytest
from PIL import Image

from app.errors import AppError
from app.services.media_storage import MAX_UPLOAD_BYTES, LocalMediaStore, validate_image
from app.workers.media_cleanup import reconcile


def png(color="red", *, size=(18, 12)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def jpeg():
    buf = io.BytesIO()
    Image.new("RGB", (12, 12), "blue").save(buf, format="JPEG")
    return buf.getvalue()


def webp():
    buf = io.BytesIO()
    Image.new("RGB", (12, 12), "blue").save(buf, format="WEBP")
    return buf.getvalue()


@pytest.mark.parametrize(
    "data,mime,filename,ext",
    [
        (png(), "image/png", "soup.PNG", "png"),
        (jpeg(), "image/jpeg", "soup.jpeg", "jpg"),
        (webp(), "image/webp", "soup.webp", "webp"),
    ],
)
def test_validate_reencodes_supported_image(data, mime, filename, ext):
    image = validate_image(data, content_type=mime, filename=filename)
    assert image.extension == ext and image.content_type == mime
    with Image.open(io.BytesIO(image.content)) as decoded:
        decoded.verify()


@pytest.mark.parametrize(
    "data,mime,filename",
    [
        (b"<svg><script>alert(1)</script></svg>", "image/svg+xml", "x.svg"),
        (b"GIF89a123456789", "image/gif", "a.gif"),
        (b"", "image/png", "a.png"),
        (b"abc", "image/png", "a.png"),
        (png(), "image/jpeg", "a.png"),
        (png(), "image/png", "a.webp"),
        (png(), "application/octet-stream", "a.png"),
        (b"Q" * (MAX_UPLOAD_BYTES + 1), "image/png", "a.png"),
    ],
)
def test_reject_invalid_or_misdeclared_media(data, mime, filename):
    with pytest.raises(AppError) as exc:
        validate_image(data, content_type=mime, filename=filename)
    assert exc.value.status_code == 422


def test_image_metadata_is_stripped_from_normalized_payload():
    data = io.BytesIO()
    img = Image.new("RGB", (10, 10), "red")
    exif = Image.Exif()
    exif[270] = "USER PRIVATE IMAGE COMMENT"
    img.save(data, "JPEG", exif=exif)
    out = validate_image(data.getvalue(), content_type="image/jpeg", filename="a.jpg")
    assert b"USER PRIVATE IMAGE COMMENT" not in out.content


def test_local_store_creates_random_private_files_and_no_client_paths(tmp_path):
    store = LocalMediaStore(tmp_path / "images")
    validated = validate_image(png(), content_type="image/png", filename="../../escape.png")
    key = store.save(validated)
    assert LocalMediaStore.is_managed_key(key)
    assert key.startswith("product-images/") and key.endswith(".png")
    assert "escape" not in key
    assert (store.root / key).is_file()
    content, mime = store.read(key)
    assert content == validated.content and mime == "image/png"
    store.delete(key)
    assert not (store.root / key).exists()


@pytest.mark.parametrize(
    "key",
    [
        "../etc/passwd",
        "/tmp/file",
        "product-images/../../etc/passwd",
        "product-images/x.png",
        "other/" + "0" * 48 + ".png",
    ],
)
def test_reject_unsafe_storage_keys(tmp_path, key):
    store = LocalMediaStore(tmp_path)
    assert not store.is_managed_key(key)
    with pytest.raises(ValueError):
        store.delete(key)
    with pytest.raises(ValueError):
        store.read(key)


def test_symlink_refused_even_for_valid_key(tmp_path):
    store = LocalMediaStore(tmp_path / "media")
    path = store.root / "product-images"
    path.mkdir(parents=True)
    private = tmp_path / "private.txt"
    private.write_text("private-data")
    key = "product-images/" + "0" * 48 + ".png"
    try:
        (store.root / key).symlink_to(private)
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows requires Developer Mode or symlink privileges.")
        raise
    with pytest.raises(OSError):
        store.read(key)
    with pytest.raises(ValueError):
        store.delete(key)
    assert private.read_text() == "private-data"


def test_orphan_cleaner_is_read_only_without_apply_and_respects_grace(tmp_path):
    store = LocalMediaStore(tmp_path)
    image = validate_image(png(), content_type="image/png", filename="x.png")
    referenced = store.save(image)
    aged = store.save(image)
    recent = store.save(image)
    old_time = time.time() - 90000
    os.utime(store.root / aged, (old_time, old_time))
    os.utime(store.root / referenced, (old_time, old_time))
    pending = reconcile(store, {referenced}, now=time.time())
    assert pending == [aged]
    assert (store.root / aged).exists()
    assert reconcile(store, {referenced}, apply=True, now=time.time()) == [aged]
    assert not (store.root / aged).exists()
    assert (store.root / recent).exists()
    assert (store.root / referenced).exists()
    with pytest.raises(ValueError):
        reconcile(store, set(), min_age_seconds=300)
