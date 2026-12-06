from __future__ import annotations

import importlib.util
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

from scripts.verify_live_schema import _normal_action, _compiled_type
from sqlalchemy import BigInteger
from sqlalchemy.dialects import postgresql

BACKEND_ROOT = Path(__file__).resolve().parents[1]
BASELINE_FILE = BACKEND_ROOT / "alembic/versions/0001_phase4_schema_baseline.py"


def load_baseline_module():
    spec = importlib.util.spec_from_file_location("phase4_baseline_revision", BASELINE_FILE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_baseline_revision_is_the_single_root_revision() -> None:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    scripts = ScriptDirectory.from_config(config)
    assert scripts.get_heads() == ["0012_customer_ai_conversations"]
    revision = scripts.get_revision("0001_phase4_baseline")
    assert revision is not None
    assert revision.down_revision is None


def test_baseline_upgrade_is_a_noop() -> None:
    module = load_baseline_module()
    assert module.revision == "0001_phase4_baseline"
    assert module.down_revision is None
    assert module.upgrade() is None


def test_baseline_downgrade_is_blocked() -> None:
    module = load_baseline_module()
    try:
        module.downgrade()
    except RuntimeError as exc:
        assert "cannot be downgraded" in str(exc)
    else:
        raise AssertionError("Baseline downgrade must be blocked.")


def test_foreign_key_delete_action_normalization() -> None:
    assert _normal_action("NO ACTION") is None
    assert _normal_action("cascade") == "CASCADE"
    assert _normal_action(" SET   NULL ") == "SET NULL"


def test_postgresql_type_compilation_uses_postgres_dialect() -> None:
    assert _compiled_type(BigInteger()) == BigInteger().compile(dialect=postgresql.dialect()).upper()


def test_baseline_stamping_state_is_idempotent_and_refuses_other_revisions() -> None:
    from scripts.stamp_baseline import BASELINE_REVISION, classify_existing_versions

    assert classify_existing_versions([]) == "stamp"
    assert classify_existing_versions([BASELINE_REVISION]) == "already_stamped"
    try:
        classify_existing_versions(["some_other_revision"])
    except ValueError as exc:
        assert "Refusing to overwrite" in str(exc)
    else:
        raise AssertionError("Stamping must refuse to overwrite another migration revision.")


def test_refresh_token_history_revision_follows_phase4_baseline() -> None:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    scripts = ScriptDirectory.from_config(config)
    revision = scripts.get_revision("0002_refresh_token_history")
    assert revision is not None
    assert revision.down_revision == "0001_phase4_baseline"
    assert not revision.is_head


def test_refresh_token_history_migration_backfills_existing_session_hashes() -> None:
    migration_file = BACKEND_ROOT / "alembic/versions/0002_refresh_token_history.py"
    source = migration_file.read_text(encoding="utf-8")
    assert "INSERT INTO user_session_refresh_tokens" in source
    assert "SELECT id, refresh_token_hash, expires_at, NULL, created_at" in source
    assert "ON CONFLICT (token_hash) DO NOTHING" in source


def test_phase4_baseline_verification_excludes_phase6_additions() -> None:
    from app.db.base import Base
    import app.models  # noqa: F401
    from scripts.verify_live_schema import PHASE6_ADDED_TABLES

    assert PHASE6_ADDED_TABLES == {
        "user_session_refresh_tokens",
        "email_verification_tokens",
        "staff_invitations",
        "auth_rate_limit_buckets",
        "email_outbox_messages",
    }
    from scripts.verify_live_schema import PHASE7_ADDED_TABLES

    assert PHASE7_ADDED_TABLES == {"customer_email_change_requests", "delivery_zone_coverages"}
    from scripts.verify_live_schema import MVP_PART07_ADDED_TABLES
    assert len(set(Base.metadata.tables) - PHASE6_ADDED_TABLES - PHASE7_ADDED_TABLES - MVP_PART07_ADDED_TABLES - {"inventory_operation_requests", "checkout_requests"}) == 34
    assert len(Base.metadata.tables) == 46


def test_refresh_token_history_downgrade_is_blocked() -> None:
    migration_file = BACKEND_ROOT / "alembic/versions/0002_refresh_token_history.py"
    spec = importlib.util.spec_from_file_location("refresh_history_revision", migration_file)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        module.downgrade()
    except RuntimeError as exc:
        assert "security evidence" in str(exc)
    else:
        raise AssertionError("Refresh-token history downgrade must be blocked.")


def test_email_verification_migration_follows_refresh_history() -> None:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    scripts = ScriptDirectory.from_config(config)
    revision = scripts.get_revision("0003_email_verification_tokens")
    assert revision is not None
    assert revision.down_revision == "0002_refresh_token_history"
    assert not revision.is_head


def test_email_verification_migration_downgrade_is_blocked() -> None:
    migration_file = BACKEND_ROOT / "alembic/versions/0003_email_verification_tokens.py"
    spec = importlib.util.spec_from_file_location("email_verification_revision", migration_file)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        module.downgrade()
    except RuntimeError as exc:
        assert "security evidence" in str(exc)
    else:
        raise AssertionError("Email-verification migration downgrade must be blocked.")


def test_staff_invitation_migration_follows_email_verification() -> None:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    scripts = ScriptDirectory.from_config(config)
    revision = scripts.get_revision("0004_staff_invitations")
    assert revision is not None
    assert revision.down_revision == "0003_email_verification_tokens"
    assert not revision.is_head


def test_staff_invitation_migration_downgrade_is_blocked() -> None:
    migration_file = BACKEND_ROOT / "alembic/versions/0004_staff_invitations.py"
    spec = importlib.util.spec_from_file_location("staff_invitation_revision", migration_file)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        module.downgrade()
    except RuntimeError as exc:
        assert "security evidence" in str(exc)
    else:
        raise AssertionError("Staff invitation downgrade must be blocked.")


def test_rate_limit_migration_follows_staff_invitations() -> None:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    scripts = ScriptDirectory.from_config(config)
    revision = scripts.get_revision("0005_auth_rate_limit_buckets")
    assert revision is not None
    assert revision.down_revision == "0004_staff_invitations"
    assert not revision.is_head
    audit_revision = scripts.get_revision("0006_auth_session_audit_indexes")
    assert audit_revision is not None
    assert audit_revision.down_revision == "0005_auth_rate_limit_buckets"
    assert not audit_revision.is_head
    outbox_revision = scripts.get_revision("0007_encrypted_email_outbox")
    assert outbox_revision is not None
    assert outbox_revision.down_revision == "0006_auth_session_audit_indexes"
    assert not outbox_revision.is_head


def test_rate_limit_migration_downgrade_is_blocked() -> None:
    migration_file = BACKEND_ROOT / "alembic/versions/0005_auth_rate_limit_buckets.py"
    spec = importlib.util.spec_from_file_location("rate_limit_revision", migration_file)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        module.downgrade()
    except RuntimeError as exc:
        assert "security evidence" in str(exc)
    else:
        raise AssertionError("Rate-limit bucket downgrade must be blocked.")


def test_phase4_baseline_verification_excludes_phase6_auth_audit_indexes() -> None:
    from scripts.verify_live_schema import PHASE6_ADDED_INDEXES

    assert PHASE6_ADDED_INDEXES == {
        "idx_audit_logs_action_created",
        "idx_audit_logs_actor_created",
    }


def test_email_outbox_migration_downgrade_is_blocked():
    migration_file = BACKEND_ROOT / "alembic/versions/0007_encrypted_email_outbox.py"
    spec = importlib.util.spec_from_file_location("email_outbox_revision", migration_file)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        module.downgrade()
    except RuntimeError as exc:
        assert "cannot be downgraded automatically" in str(exc)
    else:
        raise AssertionError("Email outbox downgrade must be blocked.")



def test_customer_email_change_migration_follows_email_outbox() -> None:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    scripts = ScriptDirectory.from_config(config)
    revision = scripts.get_revision("0008_customer_email_change_requests")
    assert revision is not None
    assert revision.down_revision == "0007_encrypted_email_outbox"
    assert not revision.is_head


def test_customer_email_change_migration_downgrade_is_blocked() -> None:
    migration_file = BACKEND_ROOT / "alembic/versions/0008_customer_email_change_requests.py"
    spec = importlib.util.spec_from_file_location("customer_email_change_revision", migration_file)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        module.downgrade()
    except RuntimeError as exc:
        assert "security evidence" in str(exc)
    else:
        raise AssertionError("Customer email-change migration downgrade must be blocked.")



def test_delivery_zone_coverage_migration_is_head_and_additive() -> None:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    scripts = ScriptDirectory.from_config(config)
    revision = scripts.get_revision("0009_delivery_zone_coverages")
    assert revision is not None
    assert revision.down_revision == "0008_customer_email_change_requests"
    assert not revision.is_head


def test_delivery_zone_coverage_downgrade_is_blocked() -> None:
    migration_file = BACKEND_ROOT / "alembic/versions/0009_delivery_zone_coverages.py"
    spec = importlib.util.spec_from_file_location("zone_coverage_revision", migration_file)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        module.downgrade()
    except RuntimeError as exc:
        assert "reviewed forward migration" in str(exc)
    else:
        raise AssertionError("Coverage deletion must not be an automatic downgrade.")


def test_inventory_idempotency_migration_precedes_checkout() -> None:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    scripts = ScriptDirectory.from_config(config)
    revision = scripts.get_revision("0010_inventory_operation_requests")
    assert revision is not None and not revision.is_head
    assert revision.down_revision == "0009_delivery_zone_coverages"


def test_inventory_idempotency_migration_downgrade_is_blocked() -> None:
    path = BACKEND_ROOT / "alembic/versions/0010_inventory_operation_requests.py"
    spec = importlib.util.spec_from_file_location("inventory_receipt_revision", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        module.downgrade()
    except RuntimeError as exc:
        assert "inventory" in str(exc).lower() or "stock" in str(exc).lower()
    else:
        raise AssertionError("Never delete durable stock retry evidence automatically")


def test_mvp_cod_checkout_migration_precedes_ai_conversations() -> None:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    scripts = ScriptDirectory.from_config(config)
    revision = scripts.get_revision("0011_mvp_cod_checkout_requests")
    assert revision is not None and not revision.is_head
    assert revision.down_revision == "0010_inventory_operation_requests"
    ai_revision = scripts.get_revision("0012_customer_ai_conversations")
    assert ai_revision is not None and ai_revision.is_head
    assert ai_revision.down_revision == "0011_mvp_cod_checkout_requests"



def test_customer_ai_conversation_migration_downgrade_is_blocked() -> None:
    path = BACKEND_ROOT / "alembic/versions/0012_customer_ai_conversations.py"
    spec = importlib.util.spec_from_file_location("customer_ai_conversation_revision", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        module.downgrade()
    except RuntimeError as exc:
        assert "conversation" in str(exc).lower() or "privacy" in str(exc).lower()
    else:
        raise AssertionError("Conversation transcripts and usage evidence require reviewed retention handling.")
