"""Guard the behavior of consolidated catalog and order repository code."""

from unittest.mock import MagicMock, Mock

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError

from app.errors import BusinessConflictError
from app.repositories.catalog import ProductImageRepository, ProductRepository
from app.repositories.orders import OrderRepository
from app.services.catalog_admin import catalog_write


def test_catalog_write_success_does_not_manage_commit():
    uow = Mock()
    with catalog_write(uow, "conflict"):
        pass
    assert not uow.mock_calls


def test_catalog_write_integrity_error_rolls_back_and_preserves_message():
    uow = Mock()
    with pytest.raises(BusinessConflictError) as caught:
        with catalog_write(uow, "specific conflict"):
            raise IntegrityError("statement", {}, ValueError("database detail"))
    assert caught.value.message == "specific conflict"
    uow.rollback.assert_called_once_with()
    uow.commit.assert_not_called()


def test_catalog_write_unexpected_exception_propagates_unchanged():
    uow = Mock()
    error = RuntimeError("unexpected")
    with pytest.raises(RuntimeError) as caught:
        with catalog_write(uow, "conflict"):
            raise error
    assert caught.value is error
    uow.rollback.assert_called_once_with()
    uow.commit.assert_not_called()


@pytest.mark.parametrize(
    "method,params,owner,locked",
    [
        ("get_for_customer", {"order_id": 9, "customer_id": 7}, True, False),
        ("get_for_customer_for_update", {"order_id": 9, "customer_id": 7}, True, True),
        (
            "get_for_customer_by_order_number",
            {"order_number": " abc ", "customer_id": 7},
            True,
            False,
        ),
        ("get_for_manager", {"order_id": 9}, False, False),
        ("get_for_update", {"order_id": 9}, False, True),
    ],
)
def test_order_detail_preserves_ownership_loading_and_locks(method, params, owner, locked):
    session = MagicMock()
    getattr(OrderRepository(session), method)(**params)
    statement = session.scalar.call_args.args[0]
    compiled = statement.compile(dialect=postgresql.dialect())
    sql = str(compiled)
    where = sql.split("WHERE", 1)[1]
    assert ("orders.customer_id =" in where) is owner
    assert ("FOR UPDATE" in sql) is locked
    assert bool(statement.get_execution_options().get("populate_existing")) is locked
    assert len(statement._with_options) == 2
    if "order_number" in params:
        assert "ABC" in compiled.params.values()


def test_public_catalog_count_and_media_share_visibility_conditions():
    session = MagicMock()
    session.scalar.return_value = 0
    products = ProductRepository(session)
    products.get_active_by_slug("rice")
    detail = session.scalar.call_args.args[0]
    products.count_active()
    count = session.scalar.call_args.args[0]
    ProductImageRepository(session).get_public_image(1)
    image = session.scalar.call_args.args[0]
    for statement in (detail, count, image):
        sql = str(statement.compile(dialect=postgresql.dialect()))
        assert "products.is_active IS true" in sql
        assert "product_variants.is_active IS true" in sql
        assert "categories.is_active IS true" in sql
        assert "products.category_id IS NULL" in sql


@pytest.mark.parametrize(
    "method,args,table,active",
    [
        ("lock_delivery_zone", (12,), "delivery_zones", True),
        ("lock_category", (2,), "categories", False),
        ("lock_product", (7,), "products", False),
    ],
)
def test_checkout_locks_in_order_repository_preserve_refresh_and_active_zone(
    method, args, table, active
):
    session = MagicMock()
    getattr(OrderRepository(session), method)(*args)
    statement = session.scalar.call_args.args[0]
    compiled = statement.compile(dialect=postgresql.dialect())
    sql = str(compiled)
    assert f"{table}.id =" in sql
    assert ("is_active IS true" in sql) is active
    assert "FOR UPDATE" in sql
    assert statement.get_execution_options()["populate_existing"] is True
    assert args[0] in compiled.params.values()


def test_checkout_receipt_lookup_is_customer_scoped_and_staged_without_commit():
    from app.models.commerce import CheckoutRequest

    session = MagicMock()
    repo = OrderRepository(session)
    repo.get_request(customer_id=7, key="checkout-test-key")
    statement = session.scalar.call_args.args[0]
    compiled = statement.compile(dialect=postgresql.dialect())
    where = str(compiled).split("WHERE", 1)[1]
    assert "customer_id =" in where and "idempotency_key =" in where
    assert set(compiled.params.values()) == {7, "checkout-test-key"}
    receipt = CheckoutRequest()
    repo.add_receipt(receipt)
    session.add.assert_called_once_with(receipt)
    session.commit.assert_not_called()
    session.rollback.assert_not_called()
