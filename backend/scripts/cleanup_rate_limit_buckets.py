"""Inspect or remove expired authentication rate-limit buckets."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from sqlalchemy import create_engine, delete, func, select

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.models.identity import AuthRateLimitBucket  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Delete expired buckets. Without this flag the command is read-only.",
    )
    args = parser.parse_args()
    settings = get_settings()
    engine = create_engine(
        settings.database_url.get_secret_value(),
        pool_pre_ping=True,
        connect_args={"connect_timeout": settings.db_connect_timeout},
    )
    try:
        if engine.dialect.name != "postgresql":
            print("FAIL: rate-limit cleanup requires PostgreSQL.")
            return 2
        with engine.begin() as connection:
            expired_count = connection.execute(
                select(func.count())
                .select_from(AuthRateLimitBucket)
                .where(AuthRateLimitBucket.expires_at < func.now())
            ).scalar_one()
            print(f"Expired rate-limit buckets found: {expired_count}")
            if not args.apply:
                print("Dry run only. Re-run with --apply to delete these expired counters.")
                return 0
            result = connection.execute(
                delete(AuthRateLimitBucket).where(AuthRateLimitBucket.expires_at < func.now())
            )
            print(f"Deleted expired rate-limit buckets: {result.rowcount or 0}")
            return 0
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL: cleanup could not complete: {type(exc).__name__}: {exc}")
        return 2
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
