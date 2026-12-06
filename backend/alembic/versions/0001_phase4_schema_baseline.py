"""Adopt the verified Phase 4 PostgreSQL schema as the Alembic baseline.

Revision ID: 0001_phase4_baseline
Revises:
Create Date: 2026-11-17

This revision intentionally performs no DDL. The initial schema is installed by
`database/postgresql/001_initial_schema.sql` and
`database/postgresql/002_phase4_schema_hardening.sql`. The owner must run the
read-only live-schema verifier before stamping this revision.
"""

from __future__ import annotations

from alembic import op  # noqa: F401

revision = "0001_phase4_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Record the already-installed Phase 4 schema as the migration baseline."""
    # Deliberately empty: the SQL bootstrap scripts already created the schema.
    pass


def downgrade() -> None:
    """Prevent an unsafe downgrade that would imply reversing the SQL baseline."""
    raise RuntimeError(
        "The Phase 4 schema baseline cannot be downgraded. "
        "Use a disposable database if you need to recreate the initial schema."
    )
