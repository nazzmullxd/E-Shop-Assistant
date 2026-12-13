"""Login audit privacy and transaction checks use actual credential validation."""

import pytest
from test_login_service import make_login

from app.errors import AuthenticationFailedError


def test_successful_login_audit_is_atomic_with_session_creation():
    service, uow, _, _, _ = make_login(verified=True)
    service.customer_login(
        email="test@example.com",
        password="not-stored-password",
        user_agent="Mozilla/5.0 Chrome/130.0 (Windows NT 10.0)",
        ip_address="198.51.100.44",
        request_id="req-login-success",
    )
    uow.commit.assert_called_once()
    uow.rollback.assert_not_called()
    event = uow.audit_logs.add.call_args.args[0]
    assert event.action == "auth.login.succeeded"
    assert event.actor_user_id == 42 and event.entity_id == "765"
    assert event.after_data["role"] == "customer"
    assert event.after_data["client"]["browser"] == "Chrome"
    assert "test@example.com" not in str(event.after_data)
    assert "not-stored-password" not in str(event.after_data)


def test_failed_login_is_audited_after_credential_transaction_rollback():
    service, uow, _, _, _ = make_login()
    uow.users.get_by_email.return_value = None
    with pytest.raises(AuthenticationFailedError):
        service.customer_login(
            email="unknown@example.com",
            password="wrong-password",
            ip_address="203.0.113.77",
            request_id="req-login-failed",
        )
    uow.rollback.assert_called_once()
    uow.commit.assert_called_once()  # Failure audit is a fresh transaction.
    event = uow.audit_logs.add.call_args.args[0]
    assert event.actor_user_id is None and event.action == "auth.login.failed"
    assert event.after_data["reason"] == "credentials_rejected"
    assert "unknown@example.com" not in str(event.after_data)
    assert "wrong-password" not in str(event.after_data)
