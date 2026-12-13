from __future__ import annotations

from decimal import Decimal

from fastapi.testclient import TestClient

from app.dependencies import get_catalog_service
from app.errors import InvalidCatalogFilterError, ResourceNotFoundError
from app.models.catalog import Category, Product, ProductImage, ProductVariant
from app.services.catalog import CategoryDetail, CategoryWithCount, ProductPage


class FakeCatalogService:
    def __init__(self) -> None:
        self.category = Category(
            id=2,
            name="Fresh Vegetables",
            slug="fresh-vegetables",
            description="Fresh seasonal vegetables.",
            image_url="/media/categories/vegetables.webp",
            parent_id=None,
            is_featured=True,
            is_active=True,
        )
        self.child = Category(
            id=3,
            name="Leafy Greens",
            slug="leafy-greens",
            image_url="/media/categories/greens.webp",
            is_active=True,
        )
        self.product = Product(
            id=10,
            name="Local Tomato",
            slug="local-tomato",
            brand="Farm Fresh",
            description="Fresh local tomatoes.",
            is_perishable=True,
            requires_expiry_tracking=True,
            is_featured=True,
            is_active=True,
            category=self.category,
            variants=[
                ProductVariant(
                    id=101,
                    product_id=10,
                    variant_name="500 g",
                    unit_code="pack",
                    package_content_quantity=Decimal("500"),
                    package_content_unit_code="g",
                    price=Decimal("65.00"),
                    compare_at_price=Decimal("75.00"),
                    allow_fractional_quantity=False,
                    is_default=True,
                    is_active=True,
                )
            ],
            images=[
                ProductImage(
                    id=501,
                    product_id=10,
                    storage_key="products/local-tomato.webp",
                    alt_text="Fresh local tomatoes",
                    sort_order=0,
                    is_primary=True,
                )
            ],
        )
        self.last_filters: dict[str, object] | None = None
        self.raise_not_found = False
        self.raise_invalid_filter = False

    def list_categories_with_counts(self):  # type: ignore[no-untyped-def]
        return [CategoryWithCount(category=self.category, product_count=12)]

    def get_category_detail(self, slug: str):  # type: ignore[no-untyped-def]
        if slug != self.category.slug or self.raise_not_found:
            raise ResourceNotFoundError("Category")
        return CategoryDetail(category=self.category, children=[self.child], product_count=12)

    def list_products(self, **kwargs):  # type: ignore[no-untyped-def]
        self.last_filters = kwargs
        if self.raise_invalid_filter:
            raise InvalidCatalogFilterError("min_price cannot be greater than max_price")
        if self.raise_not_found:
            raise ResourceNotFoundError("Category")
        return ProductPage(
            items=[self.product],
            total=1,
            limit=kwargs["limit"],
            offset=kwargs["offset"],
            available_quantities={101: Decimal("8.000")},
        )

    def get_product_detail(self, slug: str):  # type: ignore[no-untyped-def]
        if slug != self.product.slug or self.raise_not_found:
            raise ResourceNotFoundError("Product")
        return self.product

    def get_product_availability(self, variant_ids: list[int]):
        return {101: Decimal("8.000")} if 101 in variant_ids else {}


def install_catalog_service(app, service: FakeCatalogService) -> None:  # type: ignore[no-untyped-def]
    app.dependency_overrides[get_catalog_service] = lambda: service


def test_category_list_returns_active_category_count(app) -> None:  # type: ignore[no-untyped-def]
    service = FakeCatalogService()
    install_catalog_service(app, service)

    with TestClient(app) as client:
        response = client.get("/api/v1/categories")

    assert response.status_code == 200
    assert response.json()["data"][0]["slug"] == "fresh-vegetables"
    assert response.json()["data"][0]["product_count"] == 12
    app.dependency_overrides.clear()


def test_category_detail_includes_active_children(app) -> None:  # type: ignore[no-untyped-def]
    service = FakeCatalogService()
    install_catalog_service(app, service)

    with TestClient(app) as client:
        response = client.get("/api/v1/categories/fresh-vegetables")

    assert response.status_code == 200
    body = response.json()["data"]
    assert body["product_count"] == 12
    assert body["children"][0]["slug"] == "leafy-greens"
    app.dependency_overrides.clear()


def test_product_list_supports_filters_sort_and_pagination(app) -> None:  # type: ignore[no-untyped-def]
    service = FakeCatalogService()
    install_catalog_service(app, service)

    with TestClient(app) as client:
        response = client.get(
            "/api/v1/products",
            params={
                "page": 2,
                "page_size": 10,
                "q": "tomato",
                "category": "fresh-vegetables",
                "featured": "true",
                "min_price": "50",
                "max_price": "100",
                "in_stock": "true",
                "sort_by": "price_asc",
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert body["data"][0]["slug"] == "local-tomato"
    assert body["data"][0]["variants"][0]["available_quantity"] == "8.000"
    assert body["pagination"] == {
        "page": 2,
        "page_size": 10,
        "total_items": 1,
        "total_pages": 1,
        "has_next": False,
        "has_previous": True,
    }
    assert service.last_filters is not None
    assert service.last_filters["sort_by"] == "price_asc"
    assert service.last_filters["category_slug"] == "fresh-vegetables"
    app.dependency_overrides.clear()


def test_product_detail_returns_images_variants_and_stock(app) -> None:  # type: ignore[no-untyped-def]
    service = FakeCatalogService()
    install_catalog_service(app, service)

    with TestClient(app) as client:
        response = client.get("/api/v1/products/local-tomato")

    assert response.status_code == 200
    product = response.json()["data"]
    assert product["name"] == "Local Tomato"
    assert product["category"]["slug"] == "fresh-vegetables"
    assert product["images"][0]["is_primary"] is True
    assert product["variants"][0]["is_available"] is True
    assert product["variants"][0]["price"] == "65.00"
    assert product["variants"][0]["currency_code"] == "BDT"
    app.dependency_overrides.clear()


def test_product_detail_returns_consistent_not_found_for_missing_product(app) -> None:  # type: ignore[no-untyped-def]
    service = FakeCatalogService()
    service.raise_not_found = True
    install_catalog_service(app, service)

    with TestClient(app) as client:
        response = client.get("/api/v1/products/not-found")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    app.dependency_overrides.clear()


def test_invalid_catalog_filter_returns_standard_error(app) -> None:  # type: ignore[no-untyped-def]
    service = FakeCatalogService()
    service.raise_invalid_filter = True
    install_catalog_service(app, service)

    with TestClient(app) as client:
        response = client.get("/api/v1/products", params={"min_price": 500, "max_price": 100})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_CATALOG_FILTER"
    app.dependency_overrides.clear()


def test_invalid_sort_value_is_rejected_by_query_validation(app) -> None:  # type: ignore[no-untyped-def]
    install_catalog_service(app, FakeCatalogService())
    with TestClient(app) as client:
        response = client.get("/api/v1/products", params={"sort_by": "random"})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    app.dependency_overrides.clear()


def test_openapi_documents_catalog_routes(client: TestClient) -> None:
    response = client.get("/openapi.json")

    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/api/v1/categories" in paths
    assert "/api/v1/categories/{slug}" in paths
    assert "/api/v1/products" in paths
    assert "/api/v1/products/{slug}" in paths


def test_public_catalog_reads_are_not_cached_between_category_mutations(app) -> None:
    fake = FakeCatalogService()
    install_catalog_service(app, fake)
    with TestClient(app) as client:
        for path in (
            "/api/v1/categories",
            "/api/v1/categories/fresh-vegetables",
            "/api/v1/products",
            "/api/v1/products/local-tomato",
        ):
            response = client.get(path)
            assert response.status_code == 200
            assert response.headers["cache-control"] == "no-store"
    app.dependency_overrides.clear()
