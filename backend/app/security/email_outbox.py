"""Authenticated encryption for durable email payloads."""

from __future__ import annotations

import base64
import json
import os
from datetime import datetime
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import Settings

AAD = b"eshop-assistant-email-outbox:v1"
SUPPORTED_TEMPLATES = {
    "email_verification",
    "staff_invitation",
    "password_reset",
    "password_changed",
    "customer_email_change",
    "customer_email_changed",
}


class EmailPayloadError(ValueError):
    """Raised when an outbox payload cannot be safely decrypted or validated."""


class ExpiredEmailPayloadError(EmailPayloadError):
    """Raised when a one-time link expired before its email could be delivered."""


def decode_encryption_key(settings: Settings) -> bytes:
    raw = settings.email_outbox_encryption_key.get_secret_value().strip()
    if not raw:
        raise EmailPayloadError("Email outbox encryption key is not configured")
    try:
        key = base64.b64decode(
            raw + "=" * (-len(raw) % 4),
            altchars=b"-_",
            validate=True,
        )
    except Exception as exc:  # noqa: BLE001
        raise EmailPayloadError("Email outbox encryption key is invalid") from exc
    if len(key) != 32:
        raise EmailPayloadError("Email outbox encryption key must decode to 32 bytes")
    return key


def encrypt_payload(payload: dict[str, Any], *, key: bytes) -> tuple[bytes, bytes]:
    nonce = os.urandom(12)
    plaintext = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, AAD)
    return ciphertext, nonce


def decrypt_payload(ciphertext: bytes, nonce: bytes, *, key: bytes, version: int) -> dict[str, Any]:
    if version != 1 or len(nonce) != 12:
        raise EmailPayloadError("Unsupported email payload encryption version")
    try:
        plaintext = AESGCM(key).decrypt(nonce, ciphertext, AAD)
        payload = json.loads(plaintext.decode("utf-8"))
    except (InvalidTag, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise EmailPayloadError("Email payload authentication failed") from exc
    if not isinstance(payload, dict):
        raise EmailPayloadError("Email payload must be an object")
    template = payload.get("template")
    recipient = payload.get("recipient")
    token = payload.get("token")
    if template not in SUPPORTED_TEMPLATES or not isinstance(recipient, str) or not recipient:
        raise EmailPayloadError("Email payload fields are invalid")
    if template in {"password_changed", "customer_email_changed"}:
        if token is not None:
            raise EmailPayloadError("Unexpected token in notification payload")
    elif not isinstance(token, str) or not token:
        raise EmailPayloadError("Email payload token is missing")
    expiry = payload.get("expires_at")
    if expiry is not None:
        if not isinstance(expiry, str):
            raise EmailPayloadError("Email payload expiry is invalid")
        try:
            parsed_expiry = datetime.fromisoformat(expiry)
        except ValueError as exc:
            raise EmailPayloadError("Email payload expiry is invalid") from exc
        if parsed_expiry.tzinfo is None:
            raise EmailPayloadError("Email payload expiry must include a timezone")
    return payload
