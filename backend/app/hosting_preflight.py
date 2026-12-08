"""Read-only hosted configuration checks. Never connect to a database or emit secrets."""

from __future__ import annotations

import argparse
import ipaddress
import json
import re
from urllib.parse import urlsplit

from pydantic import ValidationError

from app.core.config import Settings

LINKS = {
    "email_verification_url": "/verify-email",
    "password_reset_url": "/reset-password",
    "staff_invitation_url": "/accept-staff-invitation",
    "customer_email_change_url": "/account/verify-email-change",
}


def public_origin(value: str) -> bool:
    try:
        url = urlsplit(value)
        host = url.hostname or ""
        _ = url.port
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            return False
        return (
            url.scheme == "https"
            and bool(host)
            and "." in host
            and bool(
                re.fullmatch(
                    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?",
                    host,
                    re.I,
                )
            )
            and not host.endswith(
                (
                    ".local",
                    ".internal",
                    ".localhost",
                    ".lan",
                    ".home",
                    ".localdomain",
                    ".test",
                    ".invalid",
                    ".example",
                )
            )
            and not url.username
            and not url.password
            and not url.path
            and not url.query
            and not url.fragment
            and value == f"https://{url.netloc}"
        )
    except ValueError:
        return False


def inspect_configuration(settings: Settings, frontend: str) -> list[dict]:
    checks = []

    def check(name: str, ok: bool) -> None:
        checks.append({"check": name, "status": "PASS" if ok else "FAIL"})

    check("canonical HTTPS frontend origin", public_origin(frontend))
    check("staging or production safety policy", settings.app_env in {"staging", "production"})
    check("debug disabled", not settings.app_debug)
    check(
        "exact HTTPS CORS origins",
        frontend in settings.cors_origins
        and all(public_origin(origin) for origin in settings.cors_origins),
    )
    for field, path in LINKS.items():
        check(field.upper(), getattr(settings, field) == frontend + path)
    check("absolute persistent media path configured", settings.media_storage_root.is_absolute())
    check(
        "SMTP and encrypted outbox configured",
        settings.email_delivery_mode == "smtp"
        and settings.email_outbox_enabled
        and settings.smtp_starttls,
    )
    check(
        "AI provider credential configured or external generation disabled",
        settings.ai_provider == "disabled" or bool(settings.ai_api_key.get_secret_value().strip()),
    )
    raw_url = settings.database_url.get_secret_value()
    try:
        database = urlsplit(raw_url)
        check(
            "PostgreSQL connection configured",
            database.scheme == "postgresql+psycopg"
            and bool(database.hostname)
            and bool(database.path.strip("/"))
            and "CHANGE_ME" not in raw_url,
        )
    except ValueError:
        check("PostgreSQL connection configured", False)
    return checks


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frontend-origin", required=True)
    parser.add_argument(
        "--database-deferred",
        action="store_true",
        help="Report the database as deferred; never report release readiness",
    )
    args = parser.parse_args()
    try:
        settings = Settings()
    except ValidationError as error:
        # Pydantic's default message can include raw environment values. Print field names only.
        print(
            json.dumps(
                {
                    "status": "FAIL",
                    "invalid_fields": sorted(
                        {
                            ".".join(str(part) for part in item["loc"]) or "runtime_safety_policy"
                            for item in error.errors(include_input=False, include_context=False)
                        }
                    ),
                }
            )
        )
        return 1
    checks = inspect_configuration(settings, args.frontend_origin)
    if args.database_deferred:
        for item in checks:
            if item["check"] == "PostgreSQL connection configured":
                item["status"] = "DEFERRED"
    failed = any(item["status"] == "FAIL" for item in checks)
    print(
        json.dumps(
            {
                "scope": "configuration_only_no_network",
                "checks": checks,
                "status": "FAIL" if failed else "CONFIGURATION_CHECKED",
                "release_ready": False,
                "remaining_acceptance": [
                    "database integration",
                    "persistent volume and backup",
                    "SMTP delivery",
                    "deployed browser journeys",
                ],
            },
            indent=2,
        )
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
