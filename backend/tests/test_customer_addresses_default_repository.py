"""Phase 7 Part 6: ensure fallback queries are owner-scoped and locking."""

from unittest.mock import MagicMock

from sqlalchemy.dialects import postgresql

from app.repositories.delivery import CustomerAddressRepository


def compile_sql(statement):
    result = statement.compile(dialect=postgresql.dialect())
    return str(result), result.params


def test_replacement_selection_has_owner_exclusion_stable_sort_limit_and_lock():
    session = MagicMock()
    repo = CustomerAddressRepository(session)
    repo.get_newest_other_owned_for_update(user_id=17, excluded_address_id=41)
    sql, params = compile_sql(session.scalar.call_args.args[0])
    assert "customer_addresses.user_id" in sql
    assert "customer_addresses.id !=" in sql
    assert "customer_addresses.created_at DESC" in sql
    assert "customer_addresses.id DESC" in sql
    assert "LIMIT" in sql and "FOR UPDATE" in sql
    assert 17 in params.values() and 41 in params.values()
    assert session.scalar.call_args.args[0].get_execution_options().get("populate_existing") is True
