"""Require an existing Alembic baseline before creating/applying revisions."""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy import create_engine, inspect, text  # noqa: E402

from app.config import get_settings  # noqa: E402


def main() -> int:
    settings = get_settings()
    engine = create_engine(
        settings.database_url.get_secret_value(),
        pool_pre_ping=True,
        connect_args={"connect_timeout": settings.db_connect_timeout},
    )
    try:
        with engine.connect() as connection:
            inspector = inspect(connection)
            if not inspector.has_table("alembic_version", schema="public"):
                print(
                    "FAIL: Alembic baseline is not stamped. From backend/, run "
                    "python scripts/stamp_baseline.py first."
                )
                return 1
            versions = (
                connection.execute(text("SELECT version_num FROM public.alembic_version"))
                .scalars()
                .all()
            )
            if len(versions) != 1 or not versions[0]:
                print(f"FAIL: expected exactly one Alembic head row; found {versions!r}.")
                return 1
            print(f"PASS: database migration state is initialized at revision {versions[0]}.")
            return 0
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL: could not inspect Alembic migration state: {exc}")
        return 2
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
