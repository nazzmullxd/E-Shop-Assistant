from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from sqlalchemy.dialects import postgresql

from app.repositories.delivery import CustomerAddressRepository


def _compiled(statement) -> tuple[str, dict]:
    compiled = statement.compile(dialect=postgresql.dialect())
    return str(compiled), compiled.params


def test_list_for_customer_scopes_count_and_rows_to_owner_and_orders_default_first() -> None:
    session = MagicMock()
    address = SimpleNamespace(id=41, user_id=17, is_default=True)
    session.scalar.return_value = 1
    session.scalars.return_value.all.return_value = [address]
    repository = CustomerAddressRepository(session)

    items, total = repository.list_for_customer(
        user_id=17, offset=0, limit=20, is_default=None
    )

    assert items == [address]
    assert total == 1
    count_sql, count_params = _compiled(session.scalar.call_args.args[0])
    rows_sql, rows_params = _compiled(session.scalars.call_args.args[0])
    assert "customer_addresses.user_id" in count_sql
    assert 17 in count_params.values()
    assert "customer_addresses.user_id" in rows_sql
    assert 17 in rows_params.values()
    assert "customer_addresses.is_default DESC" in rows_sql


def test_list_for_customer_can_filter_default_flag() -> None:
    session = MagicMock()
    session.scalar.return_value = 0
    session.scalars.return_value.all.return_value = []
    repository = CustomerAddressRepository(session)

    items, total = repository.list_for_customer(
        user_id=23, offset=20, limit=10, is_default=True
    )

    assert items == []
    assert total == 0
    rows_sql, params = _compiled(session.scalars.call_args.args[0])
    assert "customer_addresses.user_id" in rows_sql
    assert "customer_addresses.is_default IS true" in rows_sql
    assert 23 in params.values()
    assert 20 in params.values()
    assert 10 in params.values()


def test_get_owned_by_id_includes_both_address_and_owner_identifiers() -> None:
    session = MagicMock()
    expected = SimpleNamespace(id=91, user_id=17)
    session.scalar.return_value = expected
    repository = CustomerAddressRepository(session)

    result = repository.get_owned_by_id(user_id=17, address_id=91)

    assert result is expected
    sql, params = _compiled(session.scalar.call_args.args[0])
    assert "customer_addresses.id" in sql
    assert "customer_addresses.user_id" in sql
    assert 17 in params.values()
    assert 91 in params.values()
