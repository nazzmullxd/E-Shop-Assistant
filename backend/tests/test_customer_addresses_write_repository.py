"""SQL construction tests for address ownership, locks, and default mutation."""

from unittest.mock import MagicMock

from sqlalchemy.dialects import postgresql

from app.repositories.delivery import CustomerAddressRepository


def compile_sql(stmt):
    result = stmt.compile(dialect=postgresql.dialect())
    return str(result), result.params


def test_lock_owned_address_for_update_scoped_to_customer():
    session = MagicMock()
    repo = CustomerAddressRepository(session)
    repo.get_owned_by_id_for_update(user_id=17, address_id=41)
    sql, params = compile_sql(session.scalar.call_args.args[0])
    assert "FOR UPDATE" in sql
    assert "customer_addresses.user_id" in sql
    assert "customer_addresses.id" in sql
    assert 17 in params.values() and 41 in params.values()


def test_default_unset_always_scoped_to_owner():
    session = MagicMock()
    repo = CustomerAddressRepository(session)
    repo.clear_default_for_customer(user_id=17)
    sql, params = compile_sql(session.execute.call_args.args[0])
    assert "UPDATE customer_addresses" in sql
    assert "customer_addresses.user_id" in sql
    assert "customer_addresses.is_default IS true" in sql
    assert 17 in params.values()


def test_count_for_customer_is_scoped():
    session = MagicMock()
    session.scalar.return_value = 2
    repo = CustomerAddressRepository(session)
    assert repo.count_for_customer(user_id=17) == 2
    sql, params = compile_sql(session.scalar.call_args.args[0])
    assert "customer_addresses.user_id" in sql
    assert 17 in params.values()
