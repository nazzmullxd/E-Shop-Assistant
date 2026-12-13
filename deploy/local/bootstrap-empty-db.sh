#!/usr/bin/env bash
# One-time initialization for a NEW disposable/demo PostgreSQL volume only.
# Never run against existing application data. No users, products or demo records are seeded.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ ! -f "$HERE/.env" ]]; then
  echo 'Missing deploy/local/.env; copy .env.example and configure secrets.' >&2
  exit 2
fi
if grep -Eq '^[[:space:]]*[^#[:space:]][^=]*=.*CHANGE_ME' "$HERE/.env"; then
  echo 'Replace all CHANGE_ME placeholders in deploy/local/.env before initializing.' >&2
  exit 2
fi
DC=(docker compose --env-file "$HERE/.env" -f "$HERE/compose.yaml")
"${DC[@]}" up -d --wait --wait-timeout 120 db
# Inspect *all* public objects before touching the schema. Never infer absence from a single table.
count_query="SELECT COUNT(*) FROM pg_class c "\
"JOIN pg_namespace n ON n.oid=c.relnamespace "\
"WHERE n.nspname='public' AND c.relkind IN ('r','p','v','m','S');"
count="$("${DC[@]}" exec -T db psql -X -qAt -v ON_ERROR_STOP=1 \
  -U eshop -d eshop_assistant -c "$count_query" | tr -d '[:space:]')"
if [[ "$count" != "0" ]]; then
  echo "Refusing to bootstrap: public schema contains $count objects. This command is for an empty, disposable database only." >&2
  exit 3
fi
"${DC[@]}" build api
for sql in 001_initial_schema.sql 002_phase4_schema_hardening.sql 003_phase4_validation.sql; do
  "${DC[@]}" exec -T db psql -X -v ON_ERROR_STOP=1 -U eshop -d eshop_assistant -f "/bootstrap/$sql"
done
# Verify the baseline before Alembic records it, then apply reviewed incremental migrations.
"${DC[@]}" run --rm api python scripts/verify_live_schema.py --phase4-baseline
"${DC[@]}" run --rm api alembic stamp 0001_phase4_baseline
"${DC[@]}" run --rm api alembic upgrade head
"${DC[@]}" run --rm api python scripts/verify_live_schema.py
"${DC[@]}" run --rm api alembic current
printf '\nSchema initialized and validated. NO seed data was inserted.\n'
