from __future__ import annotations

from unittest.mock import MagicMock

from app.models.catalog import Category, Product
from app.models.commerce import Order
from app.repositories.base import BaseRepository
from app.repositories.catalog import CategoryRepository, ProductRepository
from app.repositories.orders import OrderRepository


def test_base_repository_get_uses_session_identity_map() -> None:
    session = MagicMock()
    expected = object()
    session.get.return_value = expected

    repository = BaseRepository(session, Product)

    assert repository.get(42) is expected
    session.get.assert_called_once_with(Product, 42)


def test_base_repository_add_stages_without_committing() -> None:
    session = MagicMock()
    product = Product(name="Rice", slug="rice")

    result = BaseRepository(session, Product).add(product)

    assert result is product
    session.add.assert_called_once_with(product)
    session.commit.assert_not_called()


def test_category_repository_filters_active_slug() -> None:
    session = MagicMock()
    category = Category(id=5, name="Vegetables", slug="vegetables", is_active=True)
    session.scalar.return_value = category

    result = CategoryRepository(session).get_active_by_slug("vegetables")

    assert result is category
    statement = session.scalar.call_args.args[0]
    rendered = str(statement)
    assert "categories.slug" in rendered
    assert "categories.is_active" in rendered


def test_product_repository_uses_eager_loading_for_detail() -> None:
    session = MagicMock()
    product = Product(id=7, name="Milk", slug="milk", is_active=True)
    session.scalar.return_value = product

    result = ProductRepository(session).get_active_by_slug("milk")

    assert result is product
    statement = session.scalar.call_args.args[0]
    assert len(statement._with_options) == 3


def test_order_repository_requires_customer_ownership() -> None:
    session = MagicMock()
    order = Order(id=11, order_number="EA-11", customer_id=8)
    session.scalar.return_value = order

    result = OrderRepository(session).get_for_customer(order_id=11, customer_id=8)

    assert result is order
    statement = session.scalar.call_args.args[0]
    rendered = str(statement)
    assert "orders.id" in rendered
    assert "orders.customer_id" in rendered


def test_base_repository_supports_composite_primary_keys() -> None:
    from app.models.delivery import DeliveryZoneSlot

    session = MagicMock()
    session.scalars.return_value.all.return_value = []

    result = BaseRepository(session, DeliveryZoneSlot).list_all(limit=10)

    assert result == []
    statement = session.scalars.call_args.args[0]
    assert len(statement._order_by_clauses) == 2


def test_product_repository_public_query_excludes_products_without_active_variants() -> None:
    from sqlalchemy.dialects import postgresql

    session = MagicMock()
    session.scalars.return_value.unique.return_value.all.return_value = []

    ProductRepository(session).list_active(limit=12, offset=0)

    statement = session.scalars.call_args.args[0]
    sql = str(statement.compile(dialect=postgresql.dialect()))
    assert "products.is_active IS true" in sql
    assert "product_variants.is_active IS true" in sql


def test_product_repository_applies_price_stock_and_featured_filters() -> None:
    from decimal import Decimal

    from sqlalchemy.dialects import postgresql

    session = MagicMock()
    session.scalars.return_value.unique.return_value.all.return_value = []

    ProductRepository(session).list_active(
        featured=True,
        min_price=Decimal("50"),
        max_price=Decimal("200"),
        in_stock=True,
        sort_by="price_asc",
    )

    statement = session.scalars.call_args.args[0]
    sql = str(statement.compile(dialect=postgresql.dialect()))
    assert "products.is_featured IS true" in sql
    assert "product_variants.price >=" in sql
    assert "product_variants.price <=" in sql
    assert "variant_inventory_availability.available_quantity >" in sql
    assert "ORDER BY" in sql


def test_product_repository_availability_is_bulk_loaded() -> None:
    from decimal import Decimal

    session = MagicMock()
    session.execute.return_value.all.return_value = [(11, Decimal("4.500")), (12, Decimal("0.000"))]

    result = ProductRepository(session).get_available_quantities([11, 12])

    assert result == {11: Decimal("4.500"), 12: Decimal("0.000")}
    statement = session.execute.call_args.args[0]
    assert "variant_inventory_availability" in str(statement)


def test_product_repository_skips_empty_availability_query() -> None:
    session = MagicMock()

    result = ProductRepository(session).get_available_quantities([])

    assert result == {}
    session.execute.assert_not_called()


def test_category_repository_counts_only_active_sellable_products() -> None:
    from sqlalchemy.dialects import postgresql

    session = MagicMock()
    session.execute.return_value.all.return_value = []

    CategoryRepository(session).list_active_with_product_counts()

    statement = session.execute.call_args.args[0]
    sql = str(statement.compile(dialect=postgresql.dialect()))
    assert "products.is_active IS true" in sql
    assert "product_variants.is_active IS true" in sql


def test_category_repository_counts_active_products_for_category() -> None:
    from sqlalchemy.dialects import postgresql

    session = MagicMock()
    session.scalar.return_value = 6

    result = CategoryRepository(session).count_active_products(7)

    assert result == 6
    sql = str(session.scalar.call_args.args[0].compile(dialect=postgresql.dialect()))
    assert "products.category_id" in sql
    assert "product_variants.is_active IS true" in sql


def test_public_product_repository_hides_products_in_inactive_categories() -> None:
    from sqlalchemy.dialects import postgresql

    session = MagicMock()
    session.scalars.return_value.unique.return_value.all.return_value = []

    ProductRepository(session).list_active()

    sql = str(session.scalars.call_args.args[0].compile(dialect=postgresql.dialect()))
    assert "categories.is_active IS true" in sql
    assert "products.category_id IS NULL" in sql


def test_product_repository_supports_every_documented_sort_option() -> None:
    from sqlalchemy.dialects import postgresql

    for sort_by in (
        "featured",
        "name_asc",
        "name_desc",
        "price_asc",
        "price_desc",
        "newest",
    ):
        session = MagicMock()
        session.scalars.return_value.unique.return_value.all.return_value = []
        ProductRepository(session).list_active(sort_by=sort_by)  # type: ignore[arg-type]
        statement = session.scalars.call_args.args[0]
        assert "ORDER BY" in str(statement.compile(dialect=postgresql.dialect()))


def test_order_repository_customer_update_query_keeps_owner_predicate_and_row_lock():
    session = MagicMock()
    expected = Order(id=19, order_number="COD-19", customer_id=7)
    session.scalar.return_value = expected

    result = OrderRepository(session).get_for_customer_for_update(order_id=19, customer_id=7)

    assert result is expected
    statement = session.scalar.call_args.args[0]
    rendered = str(statement)
    assert "orders.id" in rendered and "orders.customer_id" in rendered
    assert statement._for_update_arg is not None


def test_order_repository_pending_expiry_candidates_skip_locked_and_are_bounded():
    from datetime import UTC, datetime
    from sqlalchemy.dialects import postgresql

    session = MagicMock()
    session.scalars.return_value.all.return_value = [11, 12]
    cutoff = datetime(2026, 11, 18, tzinfo=UTC)

    result = OrderRepository(session).pending_expiry_candidates(created_before=cutoff, limit=2)

    assert result == [11, 12]
    statement = session.scalars.call_args.args[0]
    sql = str(statement.compile(dialect=postgresql.dialect()))
    assert "orders.status =" in sql
    assert "orders.payment_method =" in sql
    assert "orders.created_at <=" in sql
    assert "FOR UPDATE SKIP LOCKED" in sql
    assert "LIMIT" in sql


def test_order_repository_manager_list_applies_status_filter_and_count():
    from sqlalchemy.dialects import postgresql

    session = MagicMock()
    order = Order(id=4, order_number="COD-4", customer_id=8)
    session.scalars.return_value.all.return_value = [order]
    session.scalar.return_value = 1

    rows, total = OrderRepository(session).list_for_manager(
        limit=10, offset=0, status="pending",
    )

    assert rows == [order] and total == 1
    sql = str(session.scalars.call_args.args[0].compile(dialect=postgresql.dialect()))
    assert "orders.status =" in sql
    assert "orders.created_at DESC" in sql


def test_shared_filtered_page_counts_before_loading_same_filters():
    from sqlalchemy.dialects import postgresql
    from app.repositories.delivery import CustomerAddressRepository

    session = MagicMock()
    session.scalar.return_value = 0
    session.scalars.return_value.all.return_value = []
    assert CustomerAddressRepository(session).list_for_customer(
        user_id=17, is_default=False, offset=5, limit=3,
    ) == ([], 0)
    calls = [call for call in session.mock_calls if call[0] in ('scalar', 'scalars')]
    assert [call[0] for call in calls] == ['scalar', 'scalars']
    count, rows = [call.args[0].compile(dialect=postgresql.dialect()) for call in calls]
    assert str(count).split('WHERE ', 1)[1] == str(rows).split('WHERE ', 1)[1].split(' ORDER BY', 1)[0]
    assert count.params['user_id_1'] == rows.params['user_id_1'] == 17
    assert 'customer_addresses.is_default IS false' in str(rows)
    assert 'customer_addresses.is_default DESC' in str(rows)


def test_knowledge_search_retains_ranking_and_bounded_limit():
    from sqlalchemy.dialects import postgresql
    from app.repositories.knowledge import KnowledgeArticleRepository

    session = MagicMock()
    session.scalars.return_value.all.return_value = []
    repository = KnowledgeArticleRepository(session)
    for query, limit, expected in [('', 0, 1), ('rice rice milk', 99, 5)]:
        assert repository.search_published(query=query, limit=limit) == []
        statement = session.scalars.call_args.args[0]
        compiled = statement.compile(dialect=postgresql.dialect())
        sql = str(compiled)
        assert 'knowledge_articles.is_published IS true' in sql
        assert 'knowledge_articles.published_at DESC NULLS LAST' in sql
        assert len(statement._order_by_clauses) == (4 if query else 3)
        assert expected == statement._limit_clause.value
