# Local deployment

The current stack contains PostgreSQL, FastAPI, the Next.js standalone frontend, and Nginx. The gateway binds to loopback by default. Historical source archives are not deployment dependencies.

## Prerequisites

Use Python 3.11?3.13, Node 22.13+, Docker Engine/Desktop, and Compose v2 with `up --wait` support. On Windows, use Git Bash or WSL for the bootstrap shell script. Install backend development dependencies and run the source, backend, and build acceptance stages before deployment.

## Private configuration

From the repository root:

```sh
python scripts/local_setup.py
docker compose --env-file deploy/local/.env -f deploy/local/compose.yaml config -q
```

Setup generates independent database and JWT secrets for a new local configuration and preserves an existing `.env`. Review all settings privately. Keep the database password consistent with the encoded database URL. No records are seeded.

Set `CORS_ORIGINS` to the exact browser origin. The default example includes `http://127.0.0.1:8080` and `http://localhost:8080`. Review the four public email URLs when changing the host or port: `EMAIL_VERIFICATION_URL`, `PASSWORD_RESET_URL`, `STAFF_INVITATION_URL`, and `CUSTOMER_EMAIL_CHANGE_URL`. Existing `.env` files need those settings reviewed before enabling email.

Disabled AI and email are suitable for local development. External generation requires server-side provider configuration. Email workflows require SMTP and the encrypted outbox. Neither provider credentials nor private uploaded media belong in Git.

## New empty disposable database

Only for a new empty local database:

```sh
bash deploy/local/bootstrap-empty-db.sh
```

The script waits for PostgreSQL health, refuses nonempty public schemas, validates the baseline, and upgrades to Alembic head. It does not create demo accounts, catalog, or stock. Never run it against a populated database. For existing data, take a verified backup and review an upgrade plan.

## Start and inspect

```sh
docker compose --env-file deploy/local/.env -f deploy/local/compose.yaml up -d --build --wait --wait-timeout 180
python scripts/release/smoke_next.py --base-url http://127.0.0.1:8080
```

Open `/` for customers and `/manager/login` for staff. API requests use `/api/v1/`. The health endpoints distinguish process liveness from database readiness.

Nginx forwards page requests to Next.js and API/media requests to FastAPI. Next.js uses `API_INTERNAL_ORIGIN=http://api:8000` during the container build and runtime. Named `pgdata` and `media` volumes preserve application data. Current bookmark compatibility remains available for existing static-storefront URLs.

## Operational workers

Run the existing backend worker entry points under the target environment's supervisor or scheduler. Review private settings before running the email outbox or pending-order expiry worker. Media cleanup is dry-run by default; review backups and the proposed deletions before applying it. See [development](../../docs/DEVELOPMENT.md) and backend command wrappers under `scripts/backend/`.

## Acceptance and rollback

Complete live customer and staff journeys through the gateway on a verified disposable database. Test stock contention, same-key checkout replay, ownership, permissions, explicit COD cash collection, internal-note privacy, email links, provider fallback, and media persistence. Validate TLS, secure cookies, monitoring, and restoring database/media backups before public release.

Preserve a tested application image or source revision. Rehearse application rollback with the same named volumes and a migration-compatibility review. Never use `docker compose down -v` or an automatic schema downgrade to roll back an application change. The previous PHP/static-source rollback package is retained only in the separate local history archive.

A read-only smoke result does not establish transaction integrity or production acceptance. See [testing](../../docs/TESTING.md) and [remaining work](../../docs/ROADMAP.md).
