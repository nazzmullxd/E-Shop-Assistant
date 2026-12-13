"""Explicit one-time CLI bootstrap for the first Super Admin account.

Required environment variables:
  BOOTSTRAP_SUPER_ADMIN_NAME
  BOOTSTRAP_SUPER_ADMIN_USERNAME
  BOOTSTRAP_SUPER_ADMIN_EMAIL
  BOOTSTRAP_SUPER_ADMIN_PASSWORD

This script never runs automatically and never prints the supplied password.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from alembic.config import Config  # noqa: E402
from alembic.script import ScriptDirectory  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.db.session import get_session_factory  # noqa: E402
from app.db.unit_of_work import SqlAlchemyUnitOfWork  # noqa: E402
from app.errors import BusinessConflictError  # noqa: E402
from app.security.passwords import PasswordManager  # noqa: E402
from app.services.super_admin_bootstrap import SuperAdminBootstrapService  # noqa: E402


def main() -> int:
    required = {
        "BOOTSTRAP_SUPER_ADMIN_NAME": os.getenv("BOOTSTRAP_SUPER_ADMIN_NAME"),
        "BOOTSTRAP_SUPER_ADMIN_USERNAME": os.getenv("BOOTSTRAP_SUPER_ADMIN_USERNAME"),
        "BOOTSTRAP_SUPER_ADMIN_EMAIL": os.getenv("BOOTSTRAP_SUPER_ADMIN_EMAIL"),
        "BOOTSTRAP_SUPER_ADMIN_PASSWORD": os.getenv("BOOTSTRAP_SUPER_ADMIN_PASSWORD"),
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        print("Missing required environment variables: " + ", ".join(missing), file=sys.stderr)
        return 2

    session = get_session_factory()()
    uow = SqlAlchemyUnitOfWork(session)
    try:
        alembic_config = Config(str(BACKEND_ROOT / "alembic.ini"))
        alembic_config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
        expected_heads = set(ScriptDirectory.from_config(alembic_config).get_heads())
        applied_rows = (
            session.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
        )
        if set(applied_rows) != expected_heads:
            print(
                "Bootstrap refused: PostgreSQL must be upgraded to the current Alembic head "
                f"({', '.join(sorted(expected_heads))}).",
                file=sys.stderr,
            )
            return 4

        user = SuperAdminBootstrapService(
            uow=uow,
            passwords=PasswordManager(),
        ).bootstrap(
            full_name=required["BOOTSTRAP_SUPER_ADMIN_NAME"],
            username=required["BOOTSTRAP_SUPER_ADMIN_USERNAME"],
            email=required["BOOTSTRAP_SUPER_ADMIN_EMAIL"],
            password=required["BOOTSTRAP_SUPER_ADMIN_PASSWORD"],
        )
        print(
            "First Super Admin created successfully "
            f"(user_id={user.id}, username={user.username}, email={user.email})."
        )
        return 0
    except BusinessConflictError as exc:
        print(f"Bootstrap refused: {exc.message}", file=sys.stderr)
        return 3
    except Exception as exc:  # pragma: no cover - CLI runtime guard
        print(
            f"Bootstrap failed ({type(exc).__name__}). Check server logs and database state.",
            file=sys.stderr,
        )
        return 1
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
