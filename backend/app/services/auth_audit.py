"""Privacy-conscious authentication event auditing helpers."""

from __future__ import annotations

import ipaddress
import logging
from collections.abc import Mapping
from typing import Any

from app.models.audit import AuditLog

logger = logging.getLogger(__name__)

_ALLOWED_METADATA_KEYS = frozenset(
    {
        "outcome",
        "auth_method",
        "actor_type",
        "role",
        "reason",
        "browser",
        "platform",
        "device_type",
        "revoked_session_count",
        "session_count",
        "request_id",
        "email_verified",
    }
)


def classify_client(user_agent: str | None) -> dict[str, str]:
    """Reduce a raw user-agent string to coarse, non-unique client categories."""
    value = (user_agent or "").strip().lower()[:512]

    if "edg/" in value:
        browser = "Edge"
    elif "opr/" in value or "opera" in value:
        browser = "Opera"
    elif "firefox/" in value:
        browser = "Firefox"
    elif "chrome/" in value or "crios/" in value:
        browser = "Chrome"
    elif "safari/" in value:
        browser = "Safari"
    elif "curl/" in value:
        browser = "CLI"
    else:
        browser = "Unknown"

    if "ipad" in value or "tablet" in value:
        device_type = "tablet"
    elif any(marker in value for marker in ("mobile", "iphone", "android")):
        device_type = "mobile"
    elif value:
        device_type = "desktop"
    else:
        device_type = "unknown"

    if "windows" in value:
        platform = "Windows"
    elif "mac os" in value or "macintosh" in value:
        platform = "macOS"
    elif "android" in value:
        platform = "Android"
    elif "iphone" in value or "ipad" in value or "ios" in value:
        platform = "iOS"
    elif "linux" in value:
        platform = "Linux"
    else:
        platform = "Unknown"

    return {"browser": browser, "platform": platform, "device_type": device_type}


def mask_ip_address(value: object | None) -> str | None:
    """Return a coarse network prefix rather than exposing a full client IP."""
    if value is None:
        return None
    try:
        address = ipaddress.ip_address(str(value))
    except ValueError:
        return None
    prefix = 24 if address.version == 4 else 48
    network = ipaddress.ip_network(f"{address}/{prefix}", strict=False)
    return f"{network.network_address}/{prefix}"


def add_auth_audit_event(
    uow: Any,
    *,
    action: str,
    actor_user_id: int | None = None,
    session_id: int | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    metadata: Mapping[str, Any] | None = None,
) -> bool:
    """Stage a safe authentication event in the current Unit of Work.

    Raw identifiers, passwords, tokens and full user-agent strings are never
    copied into JSON metadata. The full IP is retained only in the existing
    INET column for restricted security review; API responses mask it.
    """
    repository = getattr(uow, "audit_logs", None)
    if repository is None:
        return False
    if not action.startswith("auth."):
        raise ValueError("Authentication audit actions must use the auth.* namespace.")

    safe_metadata: dict[str, Any] = {}
    for key, value in (metadata or {}).items():
        if key not in _ALLOWED_METADATA_KEYS or value is None:
            continue
        if isinstance(value, (str, int, bool)):
            safe_metadata[key] = value[:120] if isinstance(value, str) else value

    if user_agent:
        safe_metadata["client"] = classify_client(user_agent)

    parsed_ip: str | None = None
    if ip_address:
        try:
            parsed_ip = str(ipaddress.ip_address(ip_address))
        except ValueError:
            parsed_ip = None

    repository.add(
        AuditLog(
            actor_user_id=actor_user_id,
            action=action,
            entity_type="authentication",
            entity_id=str(session_id) if session_id is not None else None,
            before_data=None,
            after_data=safe_metadata,
            ip_address=parsed_ip,
        )
    )
    return True


def persist_auth_audit_event(uow: Any, **kwargs: Any) -> bool:
    """Best-effort persist an event after the business transaction was rolled back.

    A failed audit write must not replace the original generic authentication
    error. Successful security-sensitive operations stage their event in the
    same transaction via ``add_auth_audit_event`` instead.
    """
    try:
        if not add_auth_audit_event(uow, **kwargs):
            return False
        uow.commit()
        return True
    except Exception:  # noqa: BLE001 - preserve the original authentication failure.
        try:
            uow.rollback()
        except Exception:  # noqa: BLE001
            logger.exception("Could not roll back a failed authentication-audit write")
        logger.exception("Could not persist an authentication security event")
        return False


def public_auth_metadata(value: object) -> dict[str, Any]:
    """Return only approved event metadata, including coarse client categories."""
    if not isinstance(value, Mapping):
        return {}
    safe: dict[str, Any] = {}
    for key, item in value.items():
        if key == "client" and isinstance(item, Mapping):
            client = {
                client_key: client_value
                for client_key, client_value in item.items()
                if client_key in {"browser", "platform", "device_type"}
                and isinstance(client_value, str)
            }
            if client:
                safe["client"] = client
            continue
        if key not in _ALLOWED_METADATA_KEYS or item is None:
            continue
        if isinstance(item, (str, int, bool)):
            safe[key] = item[:120] if isinstance(item, str) else item
    return safe
