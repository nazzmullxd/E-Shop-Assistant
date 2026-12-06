from __future__ import annotations

from fastapi.testclient import TestClient

from app.dependencies.services import get_login_service, get_rate_limit_service
from app.services.errors import RateLimitExceededError


class BlockingRateLimiter:
    def enforce(self, rules, *, request_id=None):  # type: ignore[no-untyped-def]
        raise RateLimitExceededError(retry_after_seconds=45, scope="auth.customer.login.ip")


def test_rate_limited_login_returns_safe_429_and_retry_after(app, client: TestClient):
    app.dependency_overrides[get_rate_limit_service] = lambda: BlockingRateLimiter()
    app.dependency_overrides[get_login_service] = lambda: object()
    try:
        response = client.post(
            "/api/v1/auth/customer/login",
            json={"email": "customer@example.com", "password": "Incorrect-password-123!"},
        )
    finally:
        app.dependency_overrides.pop(get_rate_limit_service, None)
        app.dependency_overrides.pop(get_login_service, None)

    assert response.status_code == 429
    assert response.headers["retry-after"] == "45"
    assert response.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
    assert "customer@example.com" not in response.text
    assert "Incorrect-password" not in response.text
