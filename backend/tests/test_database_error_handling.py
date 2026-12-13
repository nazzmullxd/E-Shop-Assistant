from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError

from app.main import create_app


def test_integrity_error_is_returned_as_safe_conflict(test_settings) -> None:
    application = create_app(test_settings)

    @application.get("/test/integrity-error")
    def trigger_integrity_error():
        raise IntegrityError(
            "INSERT INTO users", {"password": "do-not-leak"}, RuntimeError("duplicate")
        )

    with TestClient(application) as client:
        response = client.get("/test/integrity-error")

    assert response.status_code == 409
    body = response.json()
    assert body["error"]["code"] == "DATA_INTEGRITY_CONFLICT"
    assert "do-not-leak" not in response.text
    assert body["error"]["request_id"]


def test_operational_error_is_returned_as_service_unavailable(test_settings) -> None:
    application = create_app(test_settings)

    @application.get("/test/operational-error")
    def trigger_operational_error():
        raise OperationalError("SELECT secret", {}, RuntimeError("connection refused"))

    with TestClient(application) as client:
        response = client.get("/test/operational-error")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DATABASE_UNAVAILABLE"
    assert "secret" not in response.text


def test_other_sqlalchemy_error_is_sanitized(test_settings) -> None:
    application = create_app(test_settings)

    @application.get("/test/database-error")
    def trigger_database_error():
        raise SQLAlchemyError("sensitive SQL text")

    with TestClient(application) as client:
        response = client.get("/test/database-error")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "DATABASE_OPERATION_FAILED"
    assert "sensitive SQL text" not in response.text
