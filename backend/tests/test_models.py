from __future__ import annotations

from pathlib import Path

from scripts.validate_orm_schema import extract_table_columns
from scripts.validate_orm_schema import main as validate_orm_schema
from sqlalchemy import ForeignKeyConstraint
from sqlalchemy.orm import configure_mappers

import app.models
from app.db.base import Base

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def approved_ddl_tables() -> dict[str, set[str]]:
    combined: dict[str, set[str]] = {}
    for relative_path in (
        "database/postgresql/001_initial_schema.sql",
        "database/postgresql/002_phase4_schema_hardening.sql",
        "database/postgresql/004_phase6_refresh_token_history.sql",
        "database/postgresql/005_phase6_email_verification.sql",
        "database/postgresql/006_phase6_staff_invitations.sql",
        "database/postgresql/007_phase6_auth_rate_limits.sql",
        "database/postgresql/008_phase6_auth_audit_indexes.sql",
        "database/postgresql/009_phase6_encrypted_email_outbox.sql",
        "database/postgresql/010_phase7_customer_email_change_requests.sql",
        "database/postgresql/011_phase7_delivery_zone_coverages.sql",
        "database/postgresql/012_phase9_inventory_operation_requests.sql",
        "database/postgresql/013_mvp_cod_checkout_requests.sql",
        "database/postgresql/014_mvp_customer_ai_conversations.sql",
    ):
        sql_file = PROJECT_ROOT / relative_path
        combined.update(extract_table_columns(sql_file.read_text(encoding="utf-8")))
    return combined


def test_all_approved_postgresql_tables_are_registered() -> None:
    assert len(Base.metadata.tables) == 46
    assert set(Base.metadata.tables) == set(approved_ddl_tables())


def test_orm_columns_match_approved_ddl() -> None:
    ddl_tables = approved_ddl_tables()
    for table_name, ddl_columns in ddl_tables.items():
        orm_columns = set(Base.metadata.tables[table_name].columns.keys())
        assert orm_columns == ddl_columns, table_name


def test_all_orm_tables_have_primary_keys() -> None:
    for table in Base.metadata.tables.values():
        assert len(table.primary_key.columns) > 0, table.name


def test_view_mapping_is_excluded_from_alembic_metadata() -> None:
    assert "variant_inventory_availability" not in Base.metadata.tables
    assert (
        app.models.VariantInventoryAvailability.__table__.name == "variant_inventory_availability"
    )


def test_relationship_mappers_configure() -> None:
    configure_mappers()


def test_composite_inventory_relationship_constraints_are_present() -> None:
    movement_constraints = [
        constraint
        for constraint in Base.metadata.tables["inventory_movements"].constraints
        if isinstance(constraint, ForeignKeyConstraint)
    ]
    reservation_constraints = [
        constraint
        for constraint in Base.metadata.tables["inventory_reservations"].constraints
        if isinstance(constraint, ForeignKeyConstraint)
    ]
    assert any(len(constraint.column_keys) == 2 for constraint in movement_constraints)
    assert sum(len(constraint.column_keys) == 2 for constraint in reservation_constraints) == 2


def test_normalized_unique_indexes_are_present() -> None:
    expected = {
        "users": {"uq_users_email_lower", "uq_users_username_lower"},
        "product_variants": {"uq_product_variants_sku_lower", "uq_product_variants_one_default"},
        "coupons": {"uq_coupons_code_normalized"},
    }
    for table_name, index_names in expected.items():
        actual = {index.name for index in Base.metadata.tables[table_name].indexes}
        assert index_names <= actual


def test_full_static_orm_ddl_contract_checker_passes() -> None:
    assert validate_orm_schema() == 0


def test_bootstrap_validation_rejects_seeded_data_and_destructive_statements() -> None:
    from scripts.validate_orm_schema import bootstrap_sql_errors

    view = "CREATE VIEW variant_inventory_availability AS SELECT 1;"
    for statement in (
        "INSERT INTO users VALUES (1);",
        "UPDATE users SET id = 2;",
        "DELETE FROM users;",
        "TRUNCATE TABLE users;",
        "DROP TABLE users;",
    ):
        assert bootstrap_sql_errors([view, statement])
    assert bootstrap_sql_errors(["CREATE TABLE users (id INT);"])


def test_bootstrap_validation_ignores_comment_examples() -> None:
    from scripts.validate_orm_schema import bootstrap_sql_errors

    sql = "-- Never INSERT INTO users or DROP TABLE users.\n"
    sql += "CREATE OR REPLACE VIEW variant_inventory_availability AS SELECT 1;"
    assert bootstrap_sql_errors([sql]) == []


def test_staff_invitation_model_has_single_pending_invitation_constraint() -> None:
    table = Base.metadata.tables["staff_invitations"]
    indexes = {index.name: index for index in table.indexes}
    assert indexes["uq_staff_invitations_pending_user"].unique is True
    assert (
        indexes["uq_staff_invitations_pending_user"].dialect_options["postgresql"]["where"]
        is not None
    )
    assert "accepted_at" in str(
        indexes["uq_staff_invitations_pending_user"].dialect_options["postgresql"]["where"]
    )
    assert "revoked_at" in str(
        indexes["uq_staff_invitations_pending_user"].dialect_options["postgresql"]["where"]
    )


def test_consolidated_models_keep_public_exports_and_metadata_identity() -> None:
    from app.models.commerce import CheckoutRequest
    from app.models.identity import AuthRateLimitBucket

    assert app.models.CheckoutRequest is CheckoutRequest
    assert app.models.AuthRateLimitBucket is AuthRateLimitBucket
    assert Base.metadata.tables["checkout_requests"] is CheckoutRequest.__table__
    assert Base.metadata.tables["auth_rate_limit_buckets"] is AuthRateLimitBucket.__table__


def test_domain_pagination_shares_fields_without_renaming_public_contracts() -> None:
    from app.schemas.catalog import PaginationMeta
    from app.schemas.delivery import CustomerAddressPagination
    from app.schemas.staff import StaffPaginationMeta

    for model in (CustomerAddressPagination, StaffPaginationMeta):
        schema = model.model_json_schema()
        base = PaginationMeta.model_json_schema()
        assert schema.pop("title") == model.__name__
        base.pop("title")
        assert schema == base
