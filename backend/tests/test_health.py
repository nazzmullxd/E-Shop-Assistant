from conftest import FakeDatabaseSession
from fastapi.testclient import TestClient

from app.db.session import get_db
from app.main import create_app


def test_liveness_does_not_require_database(client: TestClient) -> None:
    response = client.get("/api/v1/health/live")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "eShop Assistant Test API",
    }


def test_liveness_echoes_valid_request_id(client: TestClient) -> None:
    response = client.get(
        "/api/v1/health/live",
        headers={"X-Request-ID": "phase5-part1-check_01"},
    )

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "phase5-part1-check_01"


def test_liveness_replaces_invalid_request_id(client: TestClient) -> None:
    response = client.get(
        "/api/v1/health/live",
        headers={"X-Request-ID": "not valid / id"},
    )

    assert response.status_code == 200
    assert response.headers["X-Request-ID"]
    assert response.headers["X-Request-ID"] != "not valid / id"


def test_readiness_succeeds_when_database_query_succeeds(app) -> None:  # type: ignore[no-untyped-def]
    session = FakeDatabaseSession()

    def override_get_db():
        yield session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"database": "ok"}}


def test_readiness_returns_503_when_database_is_unavailable(app) -> None:  # type: ignore[no-untyped-def]
    session = FakeDatabaseSession(should_fail=True)

    def override_get_db():
        yield session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["error"]["code"] == "HTTP_ERROR"
    assert body["error"]["message"] == "Database is unavailable."
    assert body["error"]["request_id"]


def test_docs_are_enabled_in_local_test_environment(app) -> None:  # type: ignore[no-untyped-def]
    with TestClient(app) as client:
        response = client.get("/docs")
    assert response.status_code == 200


def test_docs_are_disabled_in_production(test_settings) -> None:  # type: ignore[no-untyped-def]
    from pydantic import SecretStr

    production_settings = test_settings.model_copy(
        update={
            "app_env": "production",
            "database_url": SecretStr("postgresql+psycopg://x:x@localhost/x"),
        }
    )
    production_app = create_app(production_settings)
    with TestClient(production_app) as client:
        response = client.get("/docs")
    assert response.status_code == 404


def test_production_debug_mode_is_rejected() -> None:
    import pytest
    from pydantic import ValidationError

    from app.config import Settings

    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="production", app_debug=True)


def test_wildcard_cors_origin_is_rejected() -> None:
    import pytest
    from pydantic import ValidationError

    from app.config import Settings

    with pytest.raises(ValidationError):
        Settings(_env_file=None, cors_origins=["*"])


def test_store_currency_code_is_normalized() -> None:
    from app.config import Settings

    settings = Settings(_env_file=None, store_currency_code="bdt")

    assert settings.store_currency_code == "BDT"


def test_invalid_store_currency_code_is_rejected() -> None:
    import pytest
    from pydantic import ValidationError

    from app.config import Settings

    with pytest.raises(ValidationError):
        Settings(_env_file=None, store_currency_code="taka")
