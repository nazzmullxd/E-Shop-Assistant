"""Send one explicit, non-secret SMTP configuration test message."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.config import get_settings  # noqa: E402
from app.services.email_delivery import EmailDeliveryService  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Send a non-secret SMTP test message")
    parser.add_argument("recipient", help="Email address that will receive the test message")
    parser.add_argument(
        "--confirm-send", action="store_true", help="Confirm that a test email should be sent"
    )
    args = parser.parse_args()
    if not args.confirm_send:
        parser.error("add --confirm-send to authorize sending a test message")
    try:
        EmailDeliveryService(get_settings()).send_test_message(args.recipient)
    except Exception as exc:  # noqa: BLE001 - CLI reports a sanitized transport error
        print(f"SMTP probe failed: {type(exc).__name__}", file=sys.stderr)
        return 1
    print("SMTP probe accepted by the configured SMTP server.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
