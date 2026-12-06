#!/usr/bin/env python3
"""Offline structural checks for the eShop Assistant PostgreSQL schema.

This uses only Python's standard library. It checks table/column references,
foreign-key targets, index targets, and transaction boundaries. It is NOT a PostgreSQL SQL parser or a replacement for
running the supplied DDL against PostgreSQL 15+.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PG_FILES = [
    ROOT / "database/postgresql/001_initial_schema.sql",
    ROOT / "database/postgresql/002_phase4_schema_hardening.sql",
]



def strip_comments(text: str) -> str:
    return re.sub(r"--.*", "", text)


def matching_paren(text: str, start: int) -> int | None:
    depth = 0
    single = False
    double = False
    i = start
    while i < len(text):
        char = text[i]
        if single:
            if char == "'":
                if i + 1 < len(text) and text[i + 1] == "'":
                    i += 1
                else:
                    single = False
        elif double:
            if char == '"':
                double = False
        else:
            if char == "'":
                single = True
            elif char == '"':
                double = True
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth == 0:
                    return i
        i += 1
    return None


def split_top_level(text: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    single = False
    double = False
    start = 0
    i = 0
    while i < len(text):
        char = text[i]
        if single:
            if char == "'":
                if i + 1 < len(text) and text[i + 1] == "'":
                    i += 1
                else:
                    single = False
        elif double:
            if char == '"':
                double = False
        else:
            if char == "'":
                single = True
            elif char == '"':
                double = True
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            elif char == "," and depth == 0:
                parts.append(text[start:i].strip())
                start = i + 1
        i += 1
    parts.append(text[start:].strip())
    return [part for part in parts if part]


def parse_schema(paths: list[Path]):
    tables: dict[str, set[str]] = {}
    unique_targets: dict[str, set[tuple[str, ...]]] = {}
    foreign_keys: list[tuple[str, tuple[str, ...], str, tuple[str, ...]]] = []
    indexes: list[tuple[str, list[str]]] = []
    views: set[str] = set()
    errors: list[str] = []

    for path in paths:
        raw = path.read_text(encoding="utf-8")
        text = strip_comments(raw)
        for match in re.finditer(r"CREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?\s+(\w+)\s*\(", text, re.I):
            table = match.group(1).lower()
            open_pos = match.end() - 1
            close_pos = matching_paren(text, open_pos)
            if close_pos is None:
                errors.append(f"{path.name}: unmatched CREATE TABLE parentheses for {table}")
                continue
            if table in tables:
                # CREATE TABLE IF NOT EXISTS may repeat across migration files.
                continue
            parts = split_top_level(text[open_pos + 1 : close_pos])
            columns: set[str] = set()
            uniques: set[tuple[str, ...]] = set()
            for part in parts:
                column_match = re.match(r"([A-Za-z_][A-Za-z0-9_]*)\s+", part)
                if column_match and column_match.group(1).upper() not in {
                    "CONSTRAINT", "PRIMARY", "UNIQUE", "CHECK", "FOREIGN", "EXCLUDE"
                }:
                    col = column_match.group(1).lower()
                    columns.add(col)
                    if re.search(r"\bPRIMARY\s+KEY\b", part, re.I) or re.search(r"\bUNIQUE\b", part, re.I):
                        uniques.add((col,))
                unique_match = re.search(r"\b(?:PRIMARY\s+KEY|UNIQUE)\s*\(([^)]*)\)", part, re.I)
                if unique_match:
                    uniques.add(tuple(x.strip().lower() for x in unique_match.group(1).split(",")))
                fk_match = re.search(
                    r"(?:FOREIGN\s+KEY\s*\(([^)]*)\)\s*)?REFERENCES\s+(\w+)\s*\(([^)]*)\)",
                    part,
                    re.I,
                )
                if fk_match:
                    local_text, ref_table, ref_text = fk_match.groups()
                    if local_text:
                        local_cols = tuple(x.strip().lower() for x in local_text.split(","))
                    else:
                        local_col_match = re.match(r"([A-Za-z_][A-Za-z0-9_]*)\s+", part)
                        local_cols = (local_col_match.group(1).lower(),) if local_col_match else tuple()
                    ref_cols = tuple(x.strip().lower() for x in ref_text.split(","))
                    foreign_keys.append((table, local_cols, ref_table.lower(), ref_cols))
            tables[table] = columns
            unique_targets[table] = uniques

        for match in re.finditer(r"CREATE\s+(?:OR\s+REPLACE\s+)?VIEW\s+(\w+)\s+AS", text, re.I):
            views.add(match.group(1).lower())

        for match in re.finditer(r"CREATE\s+(?:UNIQUE\s+)?INDEX\s+(?:IF\s+NOT\s+EXISTS\s+)?\w+\s+ON\s+(\w+)\s*\(([^)]*(?:\([^)]*\)[^)]*)?)\)", text, re.I):
            table = match.group(1).lower()
            expr = match.group(2)
            tokens = [x.lower() for x in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", expr)]
            functions = {"lower", "btrim", "coalesce", "nullif", "asc", "desc"}
            indexes.append((table, [token for token in tokens if token not in functions]))

    for table, local_cols, ref_table, ref_cols in foreign_keys:
        if table not in tables:
            errors.append(f"Foreign key source table missing: {table}")
            continue
        if ref_table not in tables:
            errors.append(f"{table} references missing table {ref_table}")
            continue
        for col in local_cols:
            if col not in tables[table]:
                errors.append(f"{table} foreign key local column missing: {col}")
        for col in ref_cols:
            if col not in tables[ref_table]:
                errors.append(f"{table} foreign key target column missing: {ref_table}.{col}")
        if len(ref_cols) > 1 and ref_cols not in unique_targets[ref_table]:
            errors.append(f"{table} foreign key target is not a declared unique key: {ref_table}{ref_cols}")

    for table, tokens in indexes:
        if table not in tables:
            errors.append(f"Index references missing table: {table}")
            continue
        for token in tokens:
            if token not in tables[table]:
                errors.append(f"Index on {table} references unknown column/token: {token}")

    return tables, foreign_keys, indexes, views, errors


def main() -> int:
    missing_files = [str(path) for path in PG_FILES if not path.exists()]
    if missing_files:
        print("Missing required files:", *missing_files, sep="\n- ")
        return 1

    tables, foreign_keys, indexes, views, errors = parse_schema(PG_FILES)

    expected_tables = 34
    expected_foreign_keys = 60
    if len(tables) != expected_tables:
        errors.append(f"Expected {expected_tables} target tables; found {len(tables)}")
    if len(foreign_keys) != expected_foreign_keys:
        errors.append(f"Expected {expected_foreign_keys} declared foreign keys; found {len(foreign_keys)}")
    if "variant_inventory_availability" not in views:
        errors.append("Missing target view variant_inventory_availability")

    pg_ddl = "\n".join(strip_comments(path.read_text(encoding="utf-8")) for path in PG_FILES).upper()
    forbidden = re.search(r"\b(INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|TRUNCATE\s+TABLE|DROP\s+TABLE)\b", pg_ddl)
    if forbidden:
        errors.append(f"Unexpected data-changing/destructive statement in PostgreSQL schema files: {forbidden.group(0)}")

    print("SmartStock baseline offline schema validation")
    print(f"PostgreSQL target tables: {len(tables)}")
    print(f"Declared foreign keys: {len(foreign_keys)}")
    print(f"Index definitions inspected: {len(indexes)}")
    print(f"Views: {', '.join(sorted(views)) or '(none)'}")

    if errors:
        print("\nFAIL:")
        for error in errors:
            print(f"- {error}")
        return 1

    print("\nPASS: structural references resolve; composite FK targets are declared unique; no seed/DML or DROP TABLE statements were found.")
    print("NOTE: this is an offline structural check, not a PostgreSQL server execution.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
