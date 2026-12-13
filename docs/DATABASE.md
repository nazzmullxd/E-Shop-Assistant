# Database and migrations

PostgreSQL 15+; never apply these SQL scripts to legacy MySQL. For a **new empty disposable**
Compose database, configure the private environment and follow [deployment](DEPLOYMENT.md), then run
`bash deploy/local/bootstrap-empty-db.sh`. It refuses a nonempty public schema, applies
`001_initial_schema.sql`, `002_phase4_schema_hardening.sql`, `003_phase4_validation.sql`, verifies
the baseline, stamps `0001_phase4_baseline`, upgrades to head and verifies the live result. No
seeds.

For local Windows development, create the baseline from the repository root:

```powershell
./scripts/database/setup-postgresql-baseline.ps1
```

With the backend virtual environment activated, run from `backend/`:

```sh
python scripts/verify_live_schema.py --phase4-baseline
python scripts/stamp_baseline.py
```

After successful verification/stamping, run `./scripts/backend/upgrade-db.ps1` from the repository
root. It checks migration state, upgrades to head and verifies the resulting schema, stopping on
failure. Use `./scripts/backend/new-migration.ps1 -Message "describe change"` when creating a
reviewed migration; it checks that a baseline/current revision is recorded before calling Alembic.

For an existing populated database, inspect current revision, back up and review an upgrade plan.
Never bootstrap an existing DB, manually stamp unverified schemas, edit applied migrations, use
`Base.metadata.create_all()` or apply reference SQL and Alembic changes twice.

## Current revisions

- `0001_phase4_schema_baseline.py`
- `0002_refresh_token_history.py`
- `0003_email_verification_tokens.py`
- `0004_staff_invitations.py`
- `0005_auth_rate_limit_buckets.py`
- `0006_auth_session_audit_indexes.py`
- `0007_encrypted_email_outbox.py`
- `0008_customer_email_change_requests.py`
- `0009_delivery_zone_coverages.py`
- `0010_inventory_operation_requests.py`
- `0011_mvp_cod_checkout_requests.py`
- `0012_customer_ai_conversations.py`

Expected head: `0012_customer_ai_conversations`. Inventory availability is a view, not an
ORM-managed table. `database/postgresql/` holds corresponding SQL references. From `backend/`,
`python scripts/validate_orm_schema.py` performs static ORM/DDL comparison;
`python scripts/verify_live_schema.py` checks the configured live schema; `alembic current` and
`alembic heads` inspect revisions. Live locking and backup/restore require separate acceptance.

## Data model

The maintained [academic design report](academic/SmartStock-Requirements-Design.pdf) contains the
conceptual and logical diagrams. SQL and ORM mappings are authoritative for the physical schema.
Some schema tables support features outside the current MVP; their presence does not imply a working
payment, coupon, scheduling, or autonomous-action feature.

Cart and order lines identify a selected variant. Batch reservations bind the same variant to an
order item and a stock batch. Order price and delivery snapshots preserve historical values.
Support-message visibility is enforced by the services. Conversation queries are owner-scoped.
Operational agent steps record the selected tool and outcome.

## Bootstrap compatibility

Baseline verification excludes the twelve tables added after the 34-table SQL bootstrap, including
`checkout_requests`. Head verification still checks all 46 ORM tables and the availability view. The
validation SQL uses an unambiguous PL/pgSQL loop variable. Applied migration files and business DDL
remain unchanged.

The online Alembic environment widens an existing `alembic_version.version_num` column from 32 to 64
characters when needed, because existing revision identifiers exceed 32 characters. This affects
migration bookkeeping only and preserves every revision ID. An already widened column needs no
further alteration. The Alembic configuration resolves paths relative to its own file.
