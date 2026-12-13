"""Read-only live PostgreSQL gates for Phase 7 Part 8.

Opt in only with TEST_DATABASE_URL pointing to a disposable database whose
Phase 4 SQL baseline and reviewed Alembic migrations have already been applied.
These tests never seed application rows, stamp versions or alter schema.
"""

from __future__ import annotations

from scripts.verify_live_schema import compare_live_schema
from sqlalchemy import text
from sqlalchemy.orm import Session


def test_phase7_live_schema_and_migration_head(postgres_session: Session) -> None:
    connection = postgres_session.connection()
    problems = compare_live_schema(connection, schema="public", include_phase6=True)
    assert problems == [], "PostgreSQL schema drift:\n" + "\n".join(problems)
    revision = connection.scalar(text("SELECT version_num FROM public.alembic_version"))
    assert revision == "0012_customer_ai_conversations"


def test_phase7_live_coverage_constraints_and_default_uniqueness(postgres_session: Session) -> None:
    connection = postgres_session.connection()
    indexes = dict(
        connection.execute(
            text(
                "SELECT indexname, indexdef FROM pg_indexes "
                "WHERE schemaname = 'public' AND tablename = 'delivery_zone_coverages'"
            )
        ).all()
    )
    required = {
        "idx_delivery_zone_coverages_city_active",
        "idx_delivery_zone_coverages_zone",
        "uq_delivery_zone_coverages_rule",
    }
    assert required.issubset(indexes), required - indexes.keys()
    rule_index = indexes["uq_delivery_zone_coverages_rule"].lower()
    assert "unique index" in rule_index
    assert "coalesce(area_key" in rule_index
    assert "coalesce(postal_code_key" in rule_index

    constraints = dict(
        connection.execute(
            text(
                "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conrelid = 'public.delivery_zone_coverages'::regclass"
            )
        ).all()
    )
    assert {
        "ck_delivery_zone_coverages_city_required",
        "ck_delivery_zone_coverages_area_nonempty",
        "ck_delivery_zone_coverages_postal_nonempty",
    }.issubset(constraints)
    assert any(
        "FOREIGN KEY" in definition.upper()
        and "delivery_zones" in definition
        and "ON DELETE CASCADE" in definition.upper()
        for definition in constraints.values()
    )

    address_indexes = dict(
        connection.execute(
            text(
                "SELECT indexname, indexdef FROM pg_indexes "
                "WHERE schemaname = 'public' AND tablename = 'customer_addresses'"
            )
        ).all()
    )
    assert "uq_customer_addresses_one_default" in address_indexes
    partial_index = address_indexes["uq_customer_addresses_one_default"].lower()
    assert "unique index" in partial_index
    assert "where" in partial_index and "is_default" in partial_index
