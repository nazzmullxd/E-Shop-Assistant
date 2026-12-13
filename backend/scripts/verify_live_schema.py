"""Read-only comparison of a live PostgreSQL schema against SQLAlchemy metadata."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy import CheckConstraint, UniqueConstraint, create_engine, inspect, text  # noqa: E402
from sqlalchemy.dialects import postgresql  # noqa: E402
from sqlalchemy.engine import Connection  # noqa: E402

import app.models  # noqa: E402,F401
from app.config import get_settings  # noqa: E402
from app.db.base import Base  # noqa: E402

APP_SCHEMA = "public"
EXPECTED_VIEW = "variant_inventory_availability"
VERSION_TABLE = "alembic_version"
# Tables added by Alembic after the SQL bootstrap. The baseline verifier must
# exclude all of them before stamping the intentionally empty first revision.
POST_BASELINE_TABLES = {
    "user_session_refresh_tokens",
    "email_verification_tokens",
    "staff_invitations",
    "auth_rate_limit_buckets",
    "email_outbox_messages",
    "customer_email_change_requests",
    "delivery_zone_coverages",
    "inventory_operation_requests",
    "checkout_requests",
    "ai_conversations",
    "ai_conversation_messages",
    "customer_ai_usage",
}
PHASE6_ADDED_INDEXES = {"idx_audit_logs_action_created", "idx_audit_logs_actor_created"}


def _compiled_type(type_: Any) -> str:
    return " ".join(type_.compile(dialect=postgresql.dialect()).upper().split())


def _normal_action(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = " ".join(value.upper().split())
    return None if normalized in {"NO ACTION", "NOACTION"} else normalized


def _foreign_key_contract_from_metadata(
    table,
) -> set[tuple[tuple[str, ...], str, tuple[str, ...], str | None]]:
    result = set()
    for constraint in table.foreign_key_constraints:
        result.add(
            (
                tuple(element.parent.name for element in constraint.elements),
                constraint.elements[0].column.table.name,
                tuple(element.column.name for element in constraint.elements),
                _normal_action(constraint.ondelete),
            )
        )
    return result


def _foreign_key_contract_from_inspector(
    items: list[dict[str, Any]],
) -> set[tuple[tuple[str, ...], str, tuple[str, ...], str | None]]:
    result = set()
    for item in items:
        options = item.get("options") or {}
        result.add(
            (
                tuple(item.get("constrained_columns") or ()),
                item.get("referred_table", ""),
                tuple(item.get("referred_columns") or ()),
                _normal_action(options.get("ondelete")),
            )
        )
    return result


def _unique_contract_from_metadata(table) -> set[tuple[str, ...]]:
    return {
        tuple(column.name for column in constraint.columns)
        for constraint in table.constraints
        if isinstance(constraint, UniqueConstraint)
    }


def _unique_contract_from_inspector(items: list[dict[str, Any]]) -> set[tuple[str, ...]]:
    return {tuple(item.get("column_names") or ()) for item in items}


def _check_count_from_metadata(table) -> int:
    return sum(isinstance(constraint, CheckConstraint) for constraint in table.constraints)


def _index_contract_from_metadata(table) -> dict[str, bool]:
    return {index.name: bool(index.unique) for index in table.indexes if index.name}


def _index_contract_from_inspector(items: list[dict[str, Any]]) -> dict[str, bool]:
    return {item["name"]: bool(item.get("unique", False)) for item in items if item.get("name")}


def compare_live_schema(
    connection: Connection,
    schema: str = APP_SCHEMA,
    *,
    include_phase6: bool = True,
) -> list[str]:
    """Return schema drift descriptions; perform only catalog reads.

    ``include_phase6=False`` validates the original Phase 4 schema before its
    Alembic baseline is stamped. Later verification includes all migrations.
    """
    inspector = inspect(connection)
    problems: list[str] = []
    expected_tables = set(Base.metadata.tables)
    if not include_phase6:
        expected_tables -= POST_BASELINE_TABLES
    actual_tables = set(inspector.get_table_names(schema=schema)) - {VERSION_TABLE}

    for name in sorted(expected_tables - actual_tables):
        problems.append(f"Missing table: {schema}.{name}")
    for name in sorted(actual_tables - expected_tables):
        problems.append(f"Unexpected table: {schema}.{name}")

    for table_name in sorted(expected_tables & actual_tables):
        table = Base.metadata.tables[table_name]
        reflected_columns = {
            column["name"]: column for column in inspector.get_columns(table_name, schema=schema)
        }
        expected_columns = set(table.columns.keys())

        for column_name in sorted(expected_columns - set(reflected_columns)):
            problems.append(f"Missing column: {table_name}.{column_name}")
        for column_name in sorted(set(reflected_columns) - expected_columns):
            problems.append(f"Unexpected column: {table_name}.{column_name}")

        for column_name in sorted(expected_columns & set(reflected_columns)):
            expected = table.columns[column_name]
            actual = reflected_columns[column_name]
            expected_type = _compiled_type(expected.type)
            actual_type = _compiled_type(actual["type"])
            if expected_type != actual_type:
                problems.append(
                    f"Type mismatch: {table_name}.{column_name}: "
                    f"ORM={expected_type}, DB={actual_type}"
                )
            if bool(expected.nullable) != bool(actual.get("nullable")):
                problems.append(
                    f"Nullability mismatch: {table_name}.{column_name}: "
                    f"ORM nullable={expected.nullable}, DB nullable={actual.get('nullable')}"
                )
            expected_identity = expected.identity is not None
            actual_identity = actual.get("identity") is not None
            if expected_identity != actual_identity:
                problems.append(
                    f"Identity mismatch: {table_name}.{column_name}: "
                    f"ORM={expected_identity}, DB={actual_identity}"
                )
            expected_default = expected.server_default is not None
            actual_default = actual.get("default") is not None
            if expected_default != actual_default and not (expected_identity and actual_identity):
                problems.append(
                    f"Server-default presence mismatch: {table_name}.{column_name}: "
                    f"ORM={expected_default}, DB={actual_default}"
                )

        expected_pk = tuple(column.name for column in table.primary_key.columns)
        actual_pk = tuple(
            inspector.get_pk_constraint(table_name, schema=schema).get("constrained_columns") or ()
        )
        if expected_pk != actual_pk:
            problems.append(
                f"Primary-key mismatch: {table_name}: ORM={expected_pk}, DB={actual_pk}"
            )

        expected_fks = _foreign_key_contract_from_metadata(table)
        actual_fks = _foreign_key_contract_from_inspector(
            inspector.get_foreign_keys(table_name, schema=schema)
        )
        if expected_fks != actual_fks:
            problems.append(
                f"Foreign-key mismatch: {table_name}: "
                f"missing={sorted(expected_fks - actual_fks)}, "
                f"unexpected={sorted(actual_fks - expected_fks)}"
            )

        expected_unique = _unique_contract_from_metadata(table)
        actual_unique = _unique_contract_from_inspector(
            inspector.get_unique_constraints(table_name, schema=schema)
        )
        if expected_unique != actual_unique:
            problems.append(
                f"Unique-constraint mismatch: {table_name}: "
                f"missing={sorted(expected_unique - actual_unique)}, "
                f"unexpected={sorted(actual_unique - expected_unique)}"
            )

        expected_checks = _check_count_from_metadata(table)
        actual_checks = len(inspector.get_check_constraints(table_name, schema=schema))
        if expected_checks != actual_checks:
            problems.append(
                f"Check-constraint count mismatch: {table_name}: "
                f"ORM={expected_checks}, DB={actual_checks}"
            )

        expected_indexes = _index_contract_from_metadata(table)
        if not include_phase6 and table_name == "audit_logs":
            expected_indexes = {
                name: unique
                for name, unique in expected_indexes.items()
                if name not in PHASE6_ADDED_INDEXES
            }
        actual_indexes = _index_contract_from_inspector(
            inspector.get_indexes(table_name, schema=schema)
        )
        missing_indexes = set(expected_indexes) - set(actual_indexes)
        if missing_indexes:
            problems.append(f"Missing indexes: {table_name}: {sorted(missing_indexes)}")
        for index_name in sorted(set(expected_indexes) & set(actual_indexes)):
            if expected_indexes[index_name] != actual_indexes[index_name]:
                problems.append(
                    f"Index uniqueness mismatch: {table_name}.{index_name}: "
                    f"ORM={expected_indexes[index_name]}, DB={actual_indexes[index_name]}"
                )

    view_names = set(inspector.get_view_names(schema=schema))
    if EXPECTED_VIEW not in view_names:
        problems.append(f"Missing view: {schema}.{EXPECTED_VIEW}")
    else:
        view_definition = inspector.get_view_definition(EXPECTED_VIEW, schema=schema) or ""
        if "inventory_reservations" not in view_definition.lower():
            problems.append(
                f"View definition mismatch: {EXPECTED_VIEW} "
                "does not reference inventory_reservations"
            )

    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only PostgreSQL schema verifier.")
    parser.add_argument(
        "--phase4-baseline",
        action="store_true",
        help="Compare only the original 34-table Phase 4 schema before Alembic baseline stamping.",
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
            print(f"FAIL: expected PostgreSQL, connected dialect is {engine.dialect.name}.")
            return 2
        with engine.connect() as connection:
            database_name = connection.execute(text("SELECT current_database()")).scalar_one()
            print(f"Checking live PostgreSQL database: {database_name}")
            problems = compare_live_schema(connection, include_phase6=not args.phase4_baseline)
        if problems:
            print(f"FAIL: {len(problems)} live schema mismatch(es):")
            for problem in problems:
                print(f" - {problem}")
            return 1
        expected_count = len(Base.metadata.tables) - (
            len(POST_BASELINE_TABLES) if args.phase4_baseline else 0
        )
        print(f"PASS: {expected_count} ORM tables match the live PostgreSQL schema.")
        print(f"PASS: {EXPECTED_VIEW} exists and includes inventory reservation logic.")
        print("Read-only verification complete; no application data or schema was modified.")
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL: live schema verification could not complete: {exc}")
        return 2
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
