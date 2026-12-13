"""Dry-run-first cleanup for successfully delivered email outbox records."""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy import create_engine, delete, func, select  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.models.email_outbox import EmailOutboxMessage  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Clean old successfully sent email outbox records")
    parser.add_argument("--retention-days", type=int, default=90)
    parser.add_argument("--apply", action="store_true", help="Delete eligible sent records")
    args = parser.parse_args()
    if args.retention_days < 30:
        parser.error("retention-days must be at least 30")

    cutoff = datetime.now(UTC) - timedelta(days=args.retention_days)
    settings = get_settings()
    engine = create_engine(settings.database_url.get_secret_value(), pool_pre_ping=True)
    try:
        with engine.begin() as connection:
            eligible = (
                select(func.count())
                .select_from(EmailOutboxMessage)
                .where(
                    EmailOutboxMessage.status == "sent",
                    EmailOutboxMessage.sent_at < cutoff,
                )
            )
            count = int(connection.scalar(eligible) or 0)
            print(f"Eligible sent messages older than {args.retention_days} days: {count}")
            print("Dead-letter and pending messages are never removed by this command.")
            if not args.apply:
                print("Dry run only. Re-run with --apply after reviewing the count.")
                return 0
            result = connection.execute(
                delete(EmailOutboxMessage).where(
                    EmailOutboxMessage.status == "sent",
                    EmailOutboxMessage.sent_at < cutoff,
                )
            )
            print(f"Deleted sent messages: {result.rowcount or 0}")
            return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
