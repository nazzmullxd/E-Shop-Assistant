from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items):
    """All tests in the PostgreSQL integration directory are opt-in by marker."""
    integration = Path(__file__).parent / "integration"
    for item in items:
        if item.path.is_relative_to(integration):
            item.add_marker(pytest.mark.integration)


class FakeDatabaseSession:
    def __init__(self, should_fail: bool = False) -> None:
        self.should_fail = should_fail

    def execute(self, statement):  # type: ignore[no-untyped-def]
        if self.should_fail:
            from sqlalchemy.exc import OperationalError

            raise OperationalError("SELECT 1", {}, RuntimeError("database offline"))
        return 1


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        _env_file=None,
        app_name="eShop Assistant Test API",
        app_env="test",
        database_url=SecretStr(
            "postgresql+psycopg://test:test@127.0.0.1:5432/eshop_assistant_test"
        ),
        cors_origins=["http://localhost:3000"],
        auth_jwt_secret_key=SecretStr("test-only-secret-key-with-at-least-32-bytes"),
    )


@pytest.fixture
def app(test_settings: Settings):
    return create_app(test_settings)


@pytest.fixture
def client(app) -> TestClient:  # type: ignore[no-untyped-def]
    return TestClient(app)


@pytest.fixture
def fake_db_override(app):  # type: ignore[no-untyped-def]
    def install(session: FakeDatabaseSession) -> None:
        def override_get_db():
            yield session

        app.dependency_overrides[get_db] = override_get_db

    yield install
    app.dependency_overrides.clear()


@pytest.fixture
def postgres_session():
    """Provide an isolated PostgreSQL connection for opt-in integration tests.

    TEST_DATABASE_URL must point to a disposable PostgreSQL test database.
    The fixture only creates a connection-local temporary table; it never
    creates, truncates or drops application tables.
    """
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests.")

    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            if connection.dialect.name != "postgresql":
                pytest.fail("TEST_DATABASE_URL must use PostgreSQL.")

            connection.execute(
                text(
                    "CREATE TEMP TABLE phase5_part4_transaction_probe "
                    "(id INTEGER PRIMARY KEY, note TEXT NOT NULL) ON COMMIT PRESERVE ROWS"
                )
            )
            connection.commit()

            session = Session(bind=connection, autoflush=False, expire_on_commit=False)
            try:
                yield session
            finally:
                session.close()
    finally:
        engine.dispose()
