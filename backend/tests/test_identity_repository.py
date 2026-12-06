from __future__ import annotations

from types import SimpleNamespace

from app.repositories.identity import UserRepository


class FakeScalars:
    def __init__(self, rows):  # type: ignore[no-untyped-def]
        self.rows = rows

    def all(self):  # type: ignore[no-untyped-def]
        return self.rows


class FakeSession:
    def __init__(self, rows):  # type: ignore[no-untyped-def]
        self.rows = rows
        self.statement = None

    def scalars(self, statement):  # type: ignore[no-untyped-def]
        self.statement = statement
        return FakeScalars(self.rows)

    def scalar(self, statement):  # type: ignore[no-untyped-def]
        self.statement = statement
        return self.rows[0] if self.rows else None


def test_login_identifier_returns_single_unambiguous_match() -> None:
    expected = SimpleNamespace(id=4)
    session = FakeSession([expected])

    result = UserRepository(session).get_by_login_identifier("  PERSON@EXAMPLE.COM  ")

    assert result is expected
    assert session.statement is not None
    assert session.statement._limit_clause.value == 2


def test_login_identifier_rejects_ambiguous_email_username_collision() -> None:
    session = FakeSession([SimpleNamespace(id=4), SimpleNamespace(id=9)])

    result = UserRepository(session).get_by_login_identifier("shared@example.com")

    assert result is None


def test_get_by_username_normalizes_case_and_whitespace() -> None:
    expected = SimpleNamespace(id=15)
    session = FakeSession([expected])

    result = UserRepository(session).get_by_username("  Stock.Manager  ")

    assert result is expected
    assert session.statement is not None
    compiled = str(session.statement.compile(compile_kwargs={"literal_binds": True}))
    assert "lower(btrim(users.username)) = 'stock.manager'" in compiled.lower()


def test_active_customer_lookup_constrains_id_role_and_active_status() -> None:
    expected = SimpleNamespace(id=21, role="customer", is_active=True)
    session = FakeSession([expected])

    result = UserRepository(session).get_active_customer_by_id(21)

    assert result is expected
    assert session.statement is not None
    compiled = str(session.statement.compile(compile_kwargs={"literal_binds": True})).lower()
    assert "users.id = 21" in compiled
    assert "users.role = 'customer'" in compiled
    assert "users.is_active is true" in compiled


def test_active_customer_lookup_returns_none_when_no_customer_matches() -> None:
    session = FakeSession([])

    result = UserRepository(session).get_active_customer_by_id(999)

    assert result is None


def test_active_customer_for_update_uses_row_lock_and_customer_filters() -> None:
    from sqlalchemy.dialects import postgresql

    session = FakeSession([SimpleNamespace(id=21, role="customer", is_active=True)])

    result = UserRepository(session).get_active_customer_by_id_for_update(21)

    assert result.id == 21
    statement = session.statement
    assert statement is not None
    sql = str(statement.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})).lower()
    assert "users.id = 21" in sql
    assert "users.role = 'customer'" in sql
    assert "users.is_active is true" in sql
    assert "for update" in sql


def test_token_queries_preserve_model_scope_lock_and_refresh_options() -> None:
    from sqlalchemy.dialects import postgresql
    from app.repositories import identity

    for name, locked_only, refresh in (
        ('PasswordResetToken', False, False),
        ('EmailVerificationToken', False, False),
        ('StaffInvitation', False, True),
        ('CustomerEmailChangeRequest', False, True),
        ('UserSessionRefreshToken', True, False),
    ):
        model = getattr(identity, name)
        session = FakeSession([])
        repo = getattr(identity, name + 'Repository')(session)
        methods = ['get_by_hash_for_update'] if locked_only else ['get_by_hash', 'get_by_hash_for_update']
        for method in methods:
            assert getattr(repo, method)('sample_hash') is None
            statement = session.statement
            locked = method.endswith('for_update')
            sql = str(statement.compile(dialect=postgresql.dialect(), compile_kwargs={'literal_binds': True}))
            assert f"{model.__tablename__}.token_hash = 'sample_hash'" in sql
            assert ('FOR UPDATE' in sql) == locked
            assert bool(statement.get_execution_options().get('populate_existing')) == (locked and refresh)


def test_token_invalidation_preserves_scope_and_optional_exclusion():
    from datetime import UTC, datetime
    from sqlalchemy.dialects import postgresql
    from app.repositories.identity import PasswordResetTokenRepository, EmailVerificationTokenRepository

    class WriteSession:
        def execute(self, statement):
            self.statement = statement
            return SimpleNamespace(rowcount=3)

    now = datetime(2026, 11, 27, tzinfo=UTC)
    for repo_type, extra in ((PasswordResetTokenRepository, {}),
                             (EmailVerificationTokenRepository, {}),
                             (EmailVerificationTokenRepository, {'exclude_token_id': 17})):
        session = WriteSession()
        repo = repo_type(session)
        assert repo.invalidate_active_for_user(user_id=21, used_at=now, **extra) == 3
        statement = session.statement
        compiled = statement.compile(dialect=postgresql.dialect(), compile_kwargs={'literal_binds': True})
        table = repo.model.__tablename__
        sql = str(compiled)
        assert sql.startswith(f'UPDATE {table} SET used_at=')
        assert f'{table}.user_id = 21' in sql
        assert f'{table}.used_at IS NULL' in sql
        assert (f'{table}.id != 17' in sql) == bool(extra)
        assert statement.get_execution_options()['synchronize_session'] is False
