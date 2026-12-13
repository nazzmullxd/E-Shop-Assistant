"""Compare registered SQLAlchemy table/column mappings with approved SQL DDL.

This is a static contract check. It does not connect to PostgreSQL and does not
prove that the DDL has been applied to a running database.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_ROOT.parent
sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy import CheckConstraint, UniqueConstraint  # noqa: E402
from sqlalchemy.dialects import postgresql  # noqa: E402
from sqlalchemy.orm import configure_mappers  # noqa: E402

import app.models  # noqa: E402,F401
from app.db.base import Base  # noqa: E402


def split_top_level(sql: str) -> list[str]:
    """Split a CREATE TABLE body on commas outside parentheses and literals."""
    parts: list[str] = []
    start = 0
    depth = 0
    in_single = False
    in_double = False
    i = 0
    while i < len(sql):
        char = sql[i]
        if char == "'" and not in_double:
            if in_single and i + 1 < len(sql) and sql[i + 1] == "'":
                i += 2
                continue
            in_single = not in_single
        elif char == '"' and not in_single:
            in_double = not in_double
        elif not in_single and not in_double:
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            elif char == "," and depth == 0:
                parts.append(sql[start:i].strip())
                start = i + 1
        i += 1
    tail = sql[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def extract_table_columns(sql_text: str) -> dict[str, set[str]]:
    """Extract column names from CREATE TABLE statements in the approved DDL."""
    result: dict[str, set[str]] = {}
    pattern = re.compile(r"CREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?\s+(\w+)\s*\(", re.I)
    for match in pattern.finditer(sql_text):
        table_name = match.group(1)
        open_paren = match.end() - 1
        depth = 0
        in_single = False
        close_paren = None
        i = open_paren
        while i < len(sql_text):
            char = sql_text[i]
            if char == "'":
                if in_single and i + 1 < len(sql_text) and sql_text[i + 1] == "'":
                    i += 2
                    continue
                in_single = not in_single
            elif not in_single:
                if char == "(":
                    depth += 1
                elif char == ")":
                    depth -= 1
                    if depth == 0:
                        close_paren = i
                        break
            i += 1
        if close_paren is None:
            raise ValueError(f"Unclosed CREATE TABLE definition: {table_name}")

        body = sql_text[open_paren + 1 : close_paren]
        columns: set[str] = set()
        for segment in split_top_level(body):
            first = segment.split(None, 1)[0].strip('"')
            if first.upper() in {"PRIMARY", "FOREIGN", "UNIQUE", "CHECK", "CONSTRAINT", "EXCLUDE"}:
                continue
            columns.add(first)
        result[table_name] = columns
    return result


def extract_table_definitions(sql_text: str) -> dict[str, dict[str, tuple[str, bool]]]:
    """Extract column SQL types and effective nullability from CREATE TABLE DDL."""
    result: dict[str, dict[str, tuple[str, bool]]] = {}
    pattern = re.compile(r"CREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?\s+(\w+)\s*\(", re.I)
    for match in pattern.finditer(sql_text):
        table_name = match.group(1)
        open_paren = match.end() - 1
        depth = 0
        in_single = False
        close_paren = None
        i = open_paren
        while i < len(sql_text):
            char = sql_text[i]
            if char == "'":
                if in_single and i + 1 < len(sql_text) and sql_text[i + 1] == "'":
                    i += 2
                    continue
                in_single = not in_single
            elif not in_single:
                if char == "(":
                    depth += 1
                elif char == ")":
                    depth -= 1
                    if depth == 0:
                        close_paren = i
                        break
            i += 1
        if close_paren is None:
            raise ValueError(f"Unclosed CREATE TABLE definition: {table_name}")

        definitions: dict[str, tuple[str, bool]] = {}
        body = sql_text[open_paren + 1 : close_paren]
        for segment in split_top_level(body):
            first = segment.split(None, 1)[0].strip('"')
            if first.upper() in {"PRIMARY", "FOREIGN", "UNIQUE", "CHECK", "CONSTRAINT", "EXCLUDE"}:
                continue
            match_type = re.match(r"^\s*\w+\s+([A-Z]+(?:\s*\([^)]*\))?)", segment, re.I)
            if not match_type:
                raise ValueError(f"Could not parse column type in {table_name}: {segment}")
            sql_type = re.sub(r"\s+", "", match_type.group(1).upper())
            if sql_type == "TIMESTAMPTZ":
                sql_type = "TIMESTAMPWITH TIMEZONE"
            elif sql_type == "TIME":
                sql_type = "TIMEWITHOUTTIMEZONE"
            nullable = not bool(re.search(r"\bNOT\s+NULL\b|\bPRIMARY\s+KEY\b", segment, re.I))
            definitions[first] = (sql_type, nullable)
        result[table_name] = definitions
    return result


def extract_foreign_keys(
    sql_text: str,
) -> dict[str, set[tuple[tuple[str, ...], str, tuple[str, ...], str | None]]]:
    """Extract local/remote column tuples and ON DELETE actions from table DDL."""
    result: dict[str, set[tuple[tuple[str, ...], str, tuple[str, ...], str | None]]] = {}
    pattern = re.compile(r"CREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?\s+(\w+)\s*\(", re.I)
    for match in pattern.finditer(sql_text):
        table_name = match.group(1)
        open_paren = match.end() - 1
        depth = 0
        in_single = False
        close_paren = None
        i = open_paren
        while i < len(sql_text):
            char = sql_text[i]
            if char == "'":
                if in_single and i + 1 < len(sql_text) and sql_text[i + 1] == "'":
                    i += 2
                    continue
                in_single = not in_single
            elif not in_single:
                if char == "(":
                    depth += 1
                elif char == ")":
                    depth -= 1
                    if depth == 0:
                        close_paren = i
                        break
            i += 1
        if close_paren is None:
            raise ValueError(f"Unclosed CREATE TABLE definition: {table_name}")

        foreign_keys: set[tuple[tuple[str, ...], str, tuple[str, ...], str | None]] = set()
        body = sql_text[open_paren + 1 : close_paren]
        for segment in split_top_level(body):
            table_level = re.search(
                r"FOREIGN\s+KEY\s*\(([^)]*)\)\s*REFERENCES\s+(\w+)\s*\(([^)]*)\)(?:\s+ON\s+DELETE\s+(CASCADE|RESTRICT|SET\s+NULL|SET\s+DEFAULT|NO\s+ACTION))?",
                segment,
                re.I,
            )
            if table_level:
                local = tuple(item.strip().strip('"') for item in table_level.group(1).split(","))
                remote = tuple(item.strip().strip('"') for item in table_level.group(3).split(","))
                action = (
                    re.sub(r"\s+", " ", table_level.group(4).upper())
                    if table_level.group(4)
                    else None
                )
                foreign_keys.add((local, table_level.group(2), remote, action))
                continue

            inline = re.match(r"^\s*(\w+)\s+", segment)
            reference = re.search(
                r"REFERENCES\s+(\w+)\s*\(([^)]*)\)(?:\s+ON\s+DELETE\s+(CASCADE|RESTRICT|SET\s+NULL|SET\s+DEFAULT|NO\s+ACTION))?",
                segment,
                re.I,
            )
            if inline and reference:
                local = (inline.group(1),)
                remote = tuple(item.strip().strip('"') for item in reference.group(2).split(","))
                action = (
                    re.sub(r"\s+", " ", reference.group(3).upper()) if reference.group(3) else None
                )
                foreign_keys.add((local, reference.group(1), remote, action))
        result[table_name] = foreign_keys
    return result


def extract_index_names(sql_text: str) -> dict[str, set[str]]:
    """Extract explicitly declared index names by table."""
    result: dict[str, set[str]] = {}
    pattern = re.compile(
        r"CREATE\s+(?:UNIQUE\s+)?INDEX(?:\s+IF\s+NOT\s+EXISTS)?\s+(\w+)\s+ON\s+(\w+)",
        re.I,
    )
    for match in pattern.finditer(sql_text):
        index_name, table_name = match.group(1), match.group(2)
        result.setdefault(table_name, set()).add(index_name)
    return result


def extract_constraint_contracts(
    sql_texts: list[str],
) -> tuple[dict[str, int], dict[str, set[tuple[str, ...]]]]:
    """Extract check-constraint counts and table UNIQUE column tuples."""
    check_counts: dict[str, int] = {}
    unique_constraints: dict[str, set[tuple[str, ...]]] = {}
    table_pattern = re.compile(r"CREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?\s+(\w+)\s*\(", re.I)
    for sql_text in sql_texts:
        for match in table_pattern.finditer(sql_text):
            table_name = match.group(1)
            open_paren = match.end() - 1
            depth = 0
            in_single = False
            close_paren = None
            i = open_paren
            while i < len(sql_text):
                char = sql_text[i]
                if char == "'":
                    if in_single and i + 1 < len(sql_text) and sql_text[i + 1] == "'":
                        i += 2
                        continue
                    in_single = not in_single
                elif not in_single:
                    if char == "(":
                        depth += 1
                    elif char == ")":
                        depth -= 1
                        if depth == 0:
                            close_paren = i
                            break
                i += 1
            if close_paren is None:
                raise ValueError(f"Unclosed CREATE TABLE definition: {table_name}")
            body = sql_text[open_paren + 1 : close_paren]
            for segment in split_top_level(body):
                if re.search(r"\bCHECK\s*\(", segment, re.I):
                    check_counts[table_name] = check_counts.get(table_name, 0) + 1
                table_unique = re.search(r"\bUNIQUE\s*\(([^)]*)\)", segment, re.I)
                if table_unique:
                    columns = tuple(
                        item.strip().strip('"') for item in table_unique.group(1).split(",")
                    )
                    unique_constraints.setdefault(table_name, set()).add(columns)
                else:
                    inline = re.match(r"^\s*(\w+)\s+", segment)
                    if inline and re.search(r"\bUNIQUE\b", segment, re.I):
                        unique_constraints.setdefault(table_name, set()).add((inline.group(1),))

        # Additive DDL may replace a named check constraint. Apply drops before
        # counting the replacement so the combined reviewed SQL contract mirrors
        # the final live schema rather than counting both historical definitions.
        for drop in re.finditer(
            r"ALTER\s+TABLE\s+(\w+)\s+DROP\s+CONSTRAINT\s+\w+",
            sql_text,
            re.I,
        ):
            table_name = drop.group(1)
            check_counts[table_name] = max(0, check_counts.get(table_name, 0) - 1)
        for alter in re.finditer(
            r"ALTER\s+TABLE\s+(\w+)\s+ADD\s+CONSTRAINT\s+\w+\s+CHECK\s*\(",
            sql_text,
            re.I,
        ):
            table_name = alter.group(1)
            check_counts[table_name] = check_counts.get(table_name, 0) + 1

    return check_counts, unique_constraints


def bootstrap_sql_errors(sql_texts: list[str]) -> list[str]:
    """Keep the bootstrap free of seeded data and destructive statements."""
    sql = "\n".join(re.sub(r"--.*", "", text) for text in sql_texts)
    errors = []
    forbidden = re.search(
        r"\b(INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|TRUNCATE\s+TABLE|DROP\s+TABLE)\b",
        sql,
        re.I,
    )
    if forbidden:
        errors.append(
            f"Unexpected data-changing/destructive bootstrap statement: {forbidden.group(0)}"
        )
    if not re.search(
        r"CREATE\s+(?:OR\s+REPLACE\s+)?VIEW\s+variant_inventory_availability\s+AS\b", sql, re.I
    ):
        errors.append("Missing bootstrap view variant_inventory_availability")
    return errors


def main() -> int:
    configure_mappers()
    ddl_files = [
        PROJECT_ROOT / "database/postgresql/001_initial_schema.sql",
        PROJECT_ROOT / "database/postgresql/002_phase4_schema_hardening.sql",
        PROJECT_ROOT / "database/postgresql/004_phase6_refresh_token_history.sql",
        PROJECT_ROOT / "database/postgresql/005_phase6_email_verification.sql",
        PROJECT_ROOT / "database/postgresql/006_phase6_staff_invitations.sql",
        PROJECT_ROOT / "database/postgresql/007_phase6_auth_rate_limits.sql",
        PROJECT_ROOT / "database/postgresql/008_phase6_auth_audit_indexes.sql",
        PROJECT_ROOT / "database/postgresql/009_phase6_encrypted_email_outbox.sql",
        PROJECT_ROOT / "database/postgresql/010_phase7_customer_email_change_requests.sql",
        PROJECT_ROOT / "database/postgresql/011_phase7_delivery_zone_coverages.sql",
        PROJECT_ROOT / "database/postgresql/012_phase9_inventory_operation_requests.sql",
        PROJECT_ROOT / "database/postgresql/013_mvp_cod_checkout_requests.sql",
        PROJECT_ROOT / "database/postgresql/014_mvp_customer_ai_conversations.sql",
    ]
    ddl_tables: dict[str, set[str]] = {}
    ddl_definitions: dict[str, dict[str, tuple[str, bool]]] = {}
    ddl_foreign_keys: dict[str, set[tuple[tuple[str, ...], str, tuple[str, ...], str | None]]] = {}
    ddl_indexes: dict[str, set[str]] = {}
    ddl_texts: list[str] = []
    for ddl_file in ddl_files:
        if not ddl_file.exists():
            print(f"FAIL: required schema file not found: {ddl_file}")
            return 1
        ddl_text = ddl_file.read_text(encoding="utf-8")
        ddl_texts.append(ddl_text)
        ddl_tables.update(extract_table_columns(ddl_text))
        ddl_definitions.update(extract_table_definitions(ddl_text))
        ddl_foreign_keys.update(extract_foreign_keys(ddl_text))
        for table_name, names in extract_index_names(ddl_text).items():
            ddl_indexes.setdefault(table_name, set()).update(names)

    ddl_check_counts, ddl_unique_constraints = extract_constraint_contracts(ddl_texts)
    orm_tables = Base.metadata.tables
    # Later migrations intentionally backfill security history; only the two
    # bootstrap DDL files must remain free of seeded data and destructive writes.
    errors: list[str] = bootstrap_sql_errors(ddl_texts[:2])
    missing_models = sorted(set(ddl_tables) - set(orm_tables))
    unexpected_models = sorted(set(orm_tables) - set(ddl_tables))
    if missing_models:
        errors.append(f"Missing ORM tables: {', '.join(missing_models)}")
    if unexpected_models:
        errors.append(f"Unexpected ORM tables: {', '.join(unexpected_models)}")

    for table_name in sorted(set(ddl_tables) & set(orm_tables)):
        ddl_columns = ddl_tables[table_name]
        orm_columns = set(orm_tables[table_name].columns.keys())
        missing_columns = sorted(ddl_columns - orm_columns)
        extra_columns = sorted(orm_columns - ddl_columns)
        if missing_columns:
            errors.append(f"{table_name}: missing columns {', '.join(missing_columns)}")
        if extra_columns:
            errors.append(f"{table_name}: unexpected columns {', '.join(extra_columns)}")
        if not orm_tables[table_name].primary_key.columns:
            errors.append(f"{table_name}: no ORM primary key configured")
        for column_name, (ddl_type, ddl_nullable) in ddl_definitions[table_name].items():
            column = orm_tables[table_name].columns[column_name]
            orm_type = re.sub(
                r"\s+", "", str(column.type.compile(dialect=postgresql.dialect())).upper()
            )
            if orm_type == "TIMESTAMPWITHTIMEZONE":
                orm_type = "TIMESTAMPWITH TIMEZONE"
            elif orm_type == "TIMEWITHOUTTIMEZONE":
                orm_type = "TIMEWITHOUTTIMEZONE"
            if ddl_type != orm_type:
                errors.append(
                    f"{table_name}.{column_name}: DDL type {ddl_type} != ORM type {orm_type}"
                )
            if ddl_nullable != column.nullable:
                errors.append(
                    f"{table_name}.{column_name}: DDL nullable={ddl_nullable} "
                    f"!= ORM nullable={column.nullable}"
                )

    for table_name in sorted(set(ddl_tables) & set(orm_tables)):
        orm_foreign_keys = set()
        for constraint in orm_tables[table_name].foreign_key_constraints:
            elements = list(constraint.elements)
            local_columns = tuple(element.parent.name for element in elements)
            remote_columns = tuple(element.column.name for element in elements)
            remote_table = elements[0].column.table.name
            ondelete = constraint.ondelete.upper() if constraint.ondelete else None
            orm_foreign_keys.add((local_columns, remote_table, remote_columns, ondelete))
        if orm_foreign_keys != ddl_foreign_keys.get(table_name, set()):
            missing = ddl_foreign_keys.get(table_name, set()) - orm_foreign_keys
            extra = orm_foreign_keys - ddl_foreign_keys.get(table_name, set())
            if missing:
                errors.append(f"{table_name}: ORM missing foreign keys {sorted(missing)}")
            if extra:
                errors.append(f"{table_name}: ORM has extra foreign keys {sorted(extra)}")

        orm_check_count = sum(
            1
            for constraint in orm_tables[table_name].constraints
            if isinstance(constraint, CheckConstraint)
        )
        expected_check_count = ddl_check_counts.get(table_name, 0)
        if orm_check_count != expected_check_count:
            errors.append(
                f"{table_name}: DDL has {expected_check_count} CHECK constraints, "
                f"ORM has {orm_check_count}"
            )

        orm_unique_constraints = {
            tuple(column.name for column in constraint.columns)
            for constraint in orm_tables[table_name].constraints
            if isinstance(constraint, UniqueConstraint)
        }
        expected_unique_constraints = ddl_unique_constraints.get(table_name, set())
        if orm_unique_constraints != expected_unique_constraints:
            errors.append(
                f"{table_name}: UNIQUE constraint mismatch; "
                f"DDL={sorted(expected_unique_constraints)}, "
                f"ORM={sorted(orm_unique_constraints)}"
            )

        orm_index_names = {index.name for index in orm_tables[table_name].indexes}
        expected_index_names = ddl_indexes.get(table_name, set())
        if orm_index_names != expected_index_names:
            missing = expected_index_names - orm_index_names
            extra = orm_index_names - expected_index_names
            if missing:
                errors.append(f"{table_name}: ORM missing indexes {sorted(missing)}")
            if extra:
                errors.append(f"{table_name}: ORM has extra indexes {sorted(extra)}")

    if "variant_inventory_availability" in orm_tables:
        errors.append("The inventory availability view must not be part of Alembic table metadata")

    print(f"DDL tables discovered: {len(ddl_tables)}")
    print(f"ORM tables registered: {len(orm_tables)}")
    print(f"ORM view mappings: {len(app.models.__all__) - len(orm_tables)}")
    print(
        "DDL foreign-key constraints discovered: "
        f"{sum(len(items) for items in ddl_foreign_keys.values())}"
    )
    print(f"DDL explicit indexes discovered: {sum(len(items) for items in ddl_indexes.values())}")
    print(f"DDL CHECK constraints discovered: {sum(ddl_check_counts.values())}")
    print(
        "DDL UNIQUE constraints discovered: "
        f"{sum(len(items) for items in ddl_unique_constraints.values())}"
    )
    if errors:
        print("\nORM/DDL contract check: FAIL")
        for error in errors:
            print(f" - {error}")
        return 1

    print("ORM/DDL table and column contract check: PASS")
    print("Mapper configuration: PASS")
    print("No PostgreSQL connection or schema mutation was performed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
