from __future__ import annotations

from unittest.mock import create_autospec

import pytest

from app.models.catalog import Category, Product
from app.models.commerce import Order
from app.repositories.catalog import CategoryRepository, ProductRepository
from app.repositories.orders import OrderRepository
from app.services.catalog import CatalogService
from app.services.order_management import CustomerOrderService
from app.services.errors import InvalidPaginationError, ResourceNotFoundError


def test_catalog_service_returns_active_product() -> None:
    products = create_autospec(ProductRepository, instance=True)
    categories = create_autospec(CategoryRepository, instance=True)
    expected = Product(id=3, name="Apples", slug="apples", is_active=True)
    products.get_active_by_slug.return_value = expected

    service = CatalogService(products=products, categories=categories)

    assert service.get_product_detail("apples") is expected
    products.get_active_by_slug.assert_called_once_with("apples")


def test_catalog_service_hides_missing_or_inactive_product() -> None:
    products = create_autospec(ProductRepository, instance=True)
    categories = create_autospec(CategoryRepository, instance=True)
    products.get_active_by_slug.return_value = None

    with pytest.raises(ResourceNotFoundError) as error:
        CatalogService(products=products, categories=categories).get_product_detail("missing")

    assert error.value.status_code == 404
    assert error.value.code == "RESOURCE_NOT_FOUND"


def test_catalog_service_validates_pagination() -> None:
    products = create_autospec(ProductRepository, instance=True)
    categories = create_autospec(CategoryRepository, instance=True)
    service = CatalogService(products=products, categories=categories)

    with pytest.raises(InvalidPaginationError, match="page_size"):
        service.list_products(limit=101)
    with pytest.raises(InvalidPaginationError, match="offset"):
        service.list_products(offset=-1)
    products.list_active.assert_not_called()


def test_catalog_service_returns_paginated_result() -> None:
    products = create_autospec(ProductRepository, instance=True)
    categories = create_autospec(CategoryRepository, instance=True)
    expected = [Product(id=1, name="Rice", slug="rice", is_active=True)]
    products.list_active.return_value = expected
    products.count_active.return_value = 37

    result = CatalogService(products=products, categories=categories).list_products(
        category_slug="staples", search="rice", limit=12, offset=24
    )

    assert result.items == expected
    assert result.total == 37
    assert result.limit == 12
    assert result.offset == 24
    products.list_active.assert_called_once_with(
        category_slug="staples",
        search="rice",
        featured=None,
        min_price=None,
        max_price=None,
        in_stock=None,
        sort_by="featured",
        limit=12,
        offset=24,
    )


def test_customer_order_service_scopes_detail_to_owner() -> None:
    orders = create_autospec(OrderRepository, instance=True)
    expected = Order(id=19, order_number="EA-19", customer_id=4)
    orders.get_for_customer.return_value = expected

    result = CustomerOrderService(orders).get_order(order_id=19, customer_id=4)

    assert result is expected
    orders.get_for_customer.assert_called_once_with(order_id=19, customer_id=4)


def test_customer_order_service_returns_same_not_found_for_other_owner() -> None:
    orders = create_autospec(OrderRepository, instance=True)
    orders.get_for_customer.return_value = None

    with pytest.raises(ResourceNotFoundError):
        CustomerOrderService(orders).get_order(order_id=19, customer_id=99)


def test_customer_order_service_validates_pagination() -> None:
    orders = create_autospec(OrderRepository, instance=True)
    service = CustomerOrderService(orders)

    with pytest.raises(InvalidPaginationError):
        service.list_orders(customer_id=1, limit=0)
    with pytest.raises(InvalidPaginationError):
        service.list_orders(customer_id=1, offset=-1)
    orders.list_for_customer.assert_not_called()


def test_catalog_service_rejects_unknown_category_filter() -> None:
    products = create_autospec(ProductRepository, instance=True)
    categories = create_autospec(CategoryRepository, instance=True)
    categories.get_active_by_slug.return_value = None

    with pytest.raises(ResourceNotFoundError):
        CatalogService(products=products, categories=categories).list_products(
            category_slug="not-a-category"
        )

    products.list_active.assert_not_called()


def test_catalog_service_rejects_inverted_price_range() -> None:
    from decimal import Decimal

    from app.services.errors import InvalidCatalogFilterError

    products = create_autospec(ProductRepository, instance=True)
    categories = create_autospec(CategoryRepository, instance=True)

    with pytest.raises(InvalidCatalogFilterError, match="min_price"):
        CatalogService(products=products, categories=categories).list_products(
            min_price=Decimal("500"), max_price=Decimal("100")
        )

    products.list_active.assert_not_called()


def test_catalog_service_forwards_catalog_filters_and_sorting() -> None:
    from decimal import Decimal

    products = create_autospec(ProductRepository, instance=True)
    categories = create_autospec(CategoryRepository, instance=True)
    categories.get_active_by_slug.return_value = Category(id=4, name="Rice", slug="rice")
    products.list_active.return_value = []
    products.count_active.return_value = 0
    products.get_available_quantities.return_value = {}

    result = CatalogService(products=products, categories=categories).list_products(
        category_slug="rice",
        search="miniket",
        featured=True,
        min_price=Decimal("100"),
        max_price=Decimal("300"),
        in_stock=True,
        sort_by="price_asc",
        limit=10,
        offset=20,
    )

    assert result.total == 0
    products.list_active.assert_called_once_with(
        category_slug="rice",
        search="miniket",
        featured=True,
        min_price=Decimal("100"),
        max_price=Decimal("300"),
        in_stock=True,
        sort_by="price_asc",
        limit=10,
        offset=20,
    )
