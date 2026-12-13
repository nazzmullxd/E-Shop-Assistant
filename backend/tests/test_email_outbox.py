from __future__ import annotations

import base64
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app.config import Settings
from app.repositories.email_outbox import ClaimedEmail
from app.security.email_outbox import EmailPayloadError, decrypt_payload, encrypt_payload
from app.services.email_outbox import EmailOutboxService
from app.workers import email_outbox as worker_module
from app.workers.email_outbox import EmailOutboxWorker

TEST_KEY = base64.urlsafe_b64encode(bytes(range(32))).decode("ascii")


def settings(**overrides):
    values = {
        "_env_file": None,
        "app_env": "test",
        "email_delivery_mode": "console",
        "email_outbox_enabled": True,
        "email_outbox_encryption_key": SecretStr(TEST_KEY),
        "email_outbox_batch_size": 10,
    }
    values.update(overrides)
    return Settings(**values)


class FakeOutboxRepository:
    def __init__(self):
        self.items = []

    def add(self, item):
        self.items.append(item)
        return item


class FakeUow:
    def __init__(self):
        self.email_outbox = FakeOutboxRepository()


def test_email_outbox_encrypts_recipient_and_one_time_token():
    uow = FakeUow()
    service = EmailOutboxService(settings())
    token = "ev_" + "sensitive-token-value" * 3
    row = service.enqueue(
        uow,
        template="email_verification",
        recipient="private.customer@example.com",
        token=token,
    )

    assert row is uow.email_outbox.items[0]
    assert row.status == "pending"
    assert row.purpose == "email_verification"
    assert row.payload_nonce and len(row.payload_nonce) == 12
    assert b"private.customer@example.com" not in row.encrypted_payload
    assert token.encode() not in row.encrypted_payload
    payload = decrypt_payload(
        row.encrypted_payload,
        row.payload_nonce,
        key=bytes(range(32)),
        version=row.encryption_version,
    )
    assert payload == {
        "template": "email_verification",
        "recipient": "private.customer@example.com",
        "token": token,
        "expires_at": None,
    }


def test_email_outbox_rejects_ciphertext_tampering_and_wrong_key():
    ciphertext, nonce = encrypt_payload(
        {"template": "password_changed", "recipient": "x@example.com", "token": None},
        key=bytes(range(32)),
    )
    with pytest.raises(EmailPayloadError):
        decrypt_payload(
            ciphertext[:-1] + bytes([ciphertext[-1] ^ 1]), nonce, key=bytes(range(32)), version=1
        )
    with pytest.raises(EmailPayloadError):
        decrypt_payload(ciphertext, nonce, key=b"x" * 32, version=1)


def test_email_outbox_rejects_unsupported_template_and_header_injection():
    service = EmailOutboxService(settings())
    with pytest.raises(ValueError, match="Unsupported"):
        service.enqueue(FakeUow(), template="arbitrary", recipient="x@example.com", token="secret")
    with pytest.raises(ValueError, match="Invalid email recipient"):
        service.enqueue(
            FakeUow(), template="password_changed", recipient="x@example.com\r\nBcc:bad", token=None
        )


def test_email_outbox_disabled_mode_does_not_persist_payload():
    uow = FakeUow()
    service = EmailOutboxService(
        Settings(_env_file=None, app_env="test", email_delivery_mode="disabled")
    )
    assert (
        service.enqueue(uow, template="password_changed", recipient="x@example.com", token=None)
        is None
    )
    assert uow.email_outbox.items == []


class FakeSession:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0
        self.closed = False

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


class FakeSessionFactory:
    def __init__(self):
        self.sessions = []

    def __call__(self):
        session = FakeSession()
        self.sessions.append(session)
        return session


class FakeWorkerRepository:
    messages: list[ClaimedEmail] = []
    statuses: dict[int, str] = {}
    failures: list[tuple[int, str, int, bool]] = []

    def __init__(self, session):
        self.session = session

    def claim_due(self, **kwargs):
        items = self.messages[: kwargs["limit"]]
        self.messages = self.messages[len(items) :]
        return items

    def mark_sent(self, *, message_id, worker_id):
        self.statuses[message_id] = "sent"
        return True

    def mark_failed(
        self, *, message_id, worker_id, error_code, retry_delay_seconds, permanent=False
    ):
        self.failures.append((message_id, error_code, retry_delay_seconds, permanent))
        status = "dead" if permanent else "pending"
        self.statuses[message_id] = status
        return status


class FakeDelivery:
    def __init__(self, error=None):
        self.error = error
        self.delivered = []

    def deliver_outbox_payload(self, payload, *, message_id):
        if self.error:
            raise self.error
        self.delivered.append((payload, message_id))


def claimed_message(*, attempt_count=1, max_attempts=8, purpose="password_changed"):
    payload = {"template": purpose, "recipient": "private@example.com", "token": None}
    ciphertext, nonce = encrypt_payload(payload, key=bytes(range(32)))
    return ClaimedEmail(
        id=91,
        message_id="<stable-message-id@outbox.eshop-assistant>",
        purpose=purpose,
        encrypted_payload=ciphertext,
        payload_nonce=nonce,
        encryption_version=1,
        attempt_count=attempt_count,
        max_attempts=max_attempts,
    )


def setup_fake_worker(monkeypatch, delivery, message):
    FakeWorkerRepository.messages = [message]
    FakeWorkerRepository.statuses = {}
    FakeWorkerRepository.failures = []
    monkeypatch.setattr(worker_module, "EmailOutboxRepository", FakeWorkerRepository)
    factory = FakeSessionFactory()
    worker = EmailOutboxWorker(
        session_factory=factory,
        settings=settings(),
        worker_id="worker-test-1",
        delivery=delivery,
    )
    return worker, factory


def test_worker_delivers_and_acknowledges_message(monkeypatch):
    delivery = FakeDelivery()
    worker, factory = setup_fake_worker(monkeypatch, delivery, claimed_message())
    result = worker.process_batch()
    assert result.claimed == 1
    assert result.sent == 1
    assert result.retried == result.dead == 0
    assert FakeWorkerRepository.statuses[91] == "sent"
    assert delivery.delivered[0][0]["recipient"] == "private@example.com"
    assert all(session.closed for session in factory.sessions)


def test_worker_schedules_exponential_retry_on_transient_failure(monkeypatch):
    delivery = FakeDelivery(TimeoutError("simulated SMTP timeout"))
    worker, _ = setup_fake_worker(monkeypatch, delivery, claimed_message(attempt_count=3))
    result = worker.process_batch()
    assert result.retried == 1
    assert result.dead == 0
    assert FakeWorkerRepository.failures == [(91, "smtp_timeout", 120, False)]


def test_worker_dead_letters_unreadable_payload(monkeypatch):
    message = claimed_message()
    message = ClaimedEmail(
        id=message.id,
        message_id=message.message_id,
        purpose=message.purpose,
        encrypted_payload=message.encrypted_payload[:-1]
        + bytes([message.encrypted_payload[-1] ^ 1]),
        payload_nonce=message.payload_nonce,
        encryption_version=message.encryption_version,
        attempt_count=1,
        max_attempts=8,
    )
    delivery = FakeDelivery()
    worker, _ = setup_fake_worker(monkeypatch, delivery, message)
    result = worker.process_batch()
    assert result.dead == 1
    assert FakeWorkerRepository.failures[0][1:] == ("payload_invalid", 30, True)
    assert delivery.delivered == []


def test_worker_dead_letters_expired_one_time_link_without_sending(monkeypatch):
    from datetime import timedelta

    payload = {
        "template": "email_verification",
        "recipient": "private@example.com",
        "token": "ev_sensitive-token",
        "expires_at": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
    }
    ciphertext, nonce = encrypt_payload(payload, key=bytes(range(32)))
    message = ClaimedEmail(
        id=92,
        message_id="<expired-message@outbox.eshop-assistant>",
        purpose="email_verification",
        encrypted_payload=ciphertext,
        payload_nonce=nonce,
        encryption_version=1,
        attempt_count=1,
        max_attempts=8,
    )
    delivery = FakeDelivery()
    worker, _ = setup_fake_worker(monkeypatch, delivery, message)
    result = worker.process_batch()
    assert result.dead == 1
    assert FakeWorkerRepository.failures[0][1] == "email_link_expired"
    assert delivery.delivered == []


def test_worker_rejects_startup_without_outbox_encryption_key():
    invalid = Settings(_env_file=None, app_env="test", email_delivery_mode="console")
    invalid.email_outbox_enabled = True
    with pytest.raises(EmailPayloadError):
        EmailOutboxWorker(session_factory=FakeSessionFactory(), settings=invalid)


class ClaimSession:
    def __init__(self, rows):
        self.rows = rows
        self.flushed = False

    def scalars(self, statement):
        return SimpleNamespace(all=lambda: self.rows)

    def flush(self):
        self.flushed = True


def test_repository_does_not_exceed_attempt_budget_when_reclaiming_expired_lease():
    from app.repositories.email_outbox import EmailOutboxRepository

    row = SimpleNamespace(
        id=101,
        message_id="<lease@outbox.eshop-assistant>",
        purpose="password_changed",
        encrypted_payload=b"cipher",
        payload_nonce=b"0123456789ab",
        encryption_version=1,
        attempt_count=8,
        max_attempts=8,
        status="processing",
        locked_at=datetime.now(UTC),
        locked_by="crashed-worker",
        dead_at=None,
        last_error_code=None,
        updated_at=None,
    )
    session = ClaimSession([row])
    claimed = EmailOutboxRepository(session).claim_due(
        worker_id="replacement-worker",
        limit=10,
        now=datetime.now(UTC),
        lease_seconds=1,
    )
    assert claimed == []
    assert row.status == "dead"
    assert row.last_error_code == "worker_lease_exhausted"
    assert row.locked_at is None and row.locked_by is None
    assert session.flushed is True


def test_customer_email_change_outbox_encrypts_new_address_and_token():
    uow = FakeUow()
    service = EmailOutboxService(settings())
    token = "ec_" + "customer-email-change-token" * 3
    row = service.enqueue(
        uow,
        template="customer_email_change",
        recipient="new.customer@example.com",
        token=token,
        expires_at=datetime(2026, 11, 18, 12, 30, tzinfo=UTC),
    )

    assert row.purpose == "customer_email_change"
    assert b"new.customer@example.com" not in row.encrypted_payload
    assert token.encode() not in row.encrypted_payload
    payload = decrypt_payload(
        row.encrypted_payload,
        row.payload_nonce,
        key=bytes(range(32)),
        version=row.encryption_version,
    )
    assert payload["template"] == "customer_email_change"
    assert payload["recipient"] == "new.customer@example.com"
    assert payload["token"] == token
    assert payload["expires_at"] == "2026-11-18T12:30:00+00:00"


def test_customer_email_changed_notice_is_tokenless():
    uow = FakeUow()
    row = EmailOutboxService(settings()).enqueue(
        uow,
        template="customer_email_changed",
        recipient="old.customer@example.com",
        token=None,
    )
    payload = decrypt_payload(
        row.encrypted_payload,
        row.payload_nonce,
        key=bytes(range(32)),
        version=row.encryption_version,
    )
    assert payload["template"] == "customer_email_changed"
    assert payload["recipient"] == "old.customer@example.com"
    assert payload["token"] is None
