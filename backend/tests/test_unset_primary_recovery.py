"""Legacy images with no primary must gain one when media is uploaded."""

from __future__ import annotations

from test_image_service import IMAGE, item, principal, setup


def test_existing_unmarked_images_gain_primary_on_new_upload(tmp_path):
    old = item(12, primary=False)
    service, uow, _ = setup(tmp_path, [old])
    fresh = service.create_image(principal=principal(), product_id=7, image=IMAGE, is_primary=False)
    assert fresh.is_primary is True
    assert old.is_primary is False
    assert uow.commits == 1
