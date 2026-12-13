"""Public catalog URL compatibility, media permission SQL and error privacy."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

from sqlalchemy.dialects import postgresql

from app.api.catalog import _product_response
from app.models.catalog import ProductImage
from app.repositories.catalog import ProductImageRepository
from app.services.media_storage import LocalMediaStore


def test_catalog_serialization_adds_relative_url_only_for_managed_media():
    product = SimpleNamespace(
        id=7,
        name="Rice",
        slug="rice",
        brand=None,
        description=None,
        ingredients=None,
        allergen_information=None,
        storage_instructions=None,
        is_perishable=False,
        requires_expiry_tracking=False,
        is_featured=False,
        category=None,
        variants=[],
        images=[
            ProductImage(
                id=11,
                product_id=7,
                storage_key="old-key",
                alt_text=None,
                sort_order=0,
                is_primary=True,
                created_at=datetime.now(UTC),
            ),
            ProductImage(
                id=12,
                product_id=7,
                storage_key="product-images/" + "a" * 48 + ".jpg",
                alt_text=None,
                sort_order=1,
                is_primary=False,
                created_at=datetime.now(UTC),
            ),
        ],
    )
    result = _product_response(product, {}, "BDT", "/api/v2")
    assert result.images[0].url is None
    assert not hasattr(result.images[0], "storage_key")
    assert result.images[1].url == "/api/v2/media/product-images/12"
    assert not hasattr(result.images[1], "storage_key")


def test_admin_image_repository_requires_public_product_visibility():
    class RecordingSession:
        query = None

        def scalar(self, statement):
            self.query = statement
            return None

    fake = RecordingSession()
    ProductImageRepository(fake).get_public_image(12)
    sql = str(fake.query.compile(dialect=postgresql.dialect()))
    assert "products.is_active IS true" in sql
    assert "product_variants.is_active IS true" in sql
    assert "categories.is_active IS true" in sql
    assert "product_images.id" in sql


def test_public_media_not_exposed_as_unvalidated_static_path(app):
    assert not any("StaticFiles" in str(type(route)) for route in app.routes)
    assert app.openapi()["paths"]["/api/v1/media/product-images/{image_id}"].keys() == {"get"}
    assert LocalMediaStore.is_managed_key("../../etc/passwd") is False


def test_catalog_literal_search_preserves_wildcard_escaping_and_selected_columns():
    from app.models.catalog import Category, Product
    from app.repositories.catalog import _literal_search

    term = r"50%_\off"
    pattern = r"%50\%\_\\off%"
    for columns in [
        (Category.name, Category.slug),
        (Product.name, Product.slug, Product.brand),
        (Product.name, Product.brand, Product.description),
    ]:
        compiled = _literal_search(term, *columns).compile(dialect=postgresql.dialect())
        assert list(compiled.params.values()) == [pattern] * len(columns)
        assert str(compiled).count("ILIKE") == len(columns)
        assert all(str(column.expression) in str(compiled) for column in columns)
