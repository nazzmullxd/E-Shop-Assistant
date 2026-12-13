"""Verify the live Phase 4 schema, then stamp its no-op Alembic baseline."""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from scripts.verify_live_schema import compare_live_schema  # noqa: E402
from sqlalchemy import create_engine, inspect, text  # noqa: E402

from app.config import get_settings  # noqa: E402

BASELINE_REVISION = "0001_phase4_baseline"


def classify_existing_versions(versions: list[str]) -> str:
    """Return the safe action for the currently recorded Alembic revisions."""
    if not versions:
        return "stamp"
    if versions == [BASELINE_REVISION]:
        return "already_stamped"
    raise ValueError(f"Refusing to overwrite existing migration state: {versions!r}.")


def main() -> int:
    settings = get_settings()
    engine = create_engine(
        settings.database_url.get_secret_value(),
        pool_pre_ping=True,
        connect_args={"connect_timeout": settings.db_connect_timeout},
    )
    try:
        if engine.dialect.name != "postgresql":
            print("FAIL: baseline stamping requires PostgreSQL.")
            return 2
        with engine.connect() as connection:
            database_name = connection.execute(text("SELECT current_database()")).scalar_one()
            problems = compare_live_schema(connection, include_phase6=False)
            if problems:
                print(
                    f"FAIL: refusing to stamp {database_name}; "
                    "live schema does not match ORM metadata:"
                )
                for problem in problems:
                    print(f" - {problem}")
                return 1
            inspector = inspect(connection)
            if inspector.has_table("alembic_version", schema="public"):
                versions = (
                    connection.execute(text("SELECT version_num FROM public.alembic_version"))
                    .scalars()
                    .all()
                )
                try:
                    state = classify_existing_versions(versions)
                except ValueError as exc:
                    print(f"FAIL: {exc}")
                    return 1
                if state == "already_stamped":
                    print(f"Already stamped: {database_name} at {BASELINE_REVISION}.")
                    return 0

        config = Config(str(BACKEND_ROOT / "alembic.ini"))
        config.set_main_option(
            "sqlalchemy.url", settings.database_url.get_secret_value().replace("%", "%%")
        )
        command.stamp(config, BASELINE_REVISION)
        print(f"PASS: verified schema and stamped {database_name} at {BASELINE_REVISION}.")
        print(
            "Stamping created/updated only Alembic's version marker; no application "
            "tables or rows were changed."
        )
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL: baseline stamping did not complete: {exc}")
        return 2
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
