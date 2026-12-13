# Development

Use Python 3.11 to 3.13 and Node 22.13+. PostgreSQL is required for persistent application
workflows. Keep configuration private. The committed examples contain placeholders only.

## Backend

From the repository root:

```sh
cd backend
python -m venv .venv
# Unix: source .venv/bin/activate
# PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

Copy `backend/.env.example` to `backend/.env`. Configure the database URL, JWT secret, and exact
browser origin. Follow [database setup](DATABASE.md) before live transactions. From `backend/`,
start the API with:

```sh
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Liveness is `/api/v1/health/live`. Database readiness is `/api/v1/health/ready`.

## Frontend

```sh
cd web
npm ci --ignore-scripts --no-audit --no-fund
npm run dev
```

Open `http://localhost:3000`. The server-only `API_INTERNAL_ORIGIN` defaults to
`http://127.0.0.1:8000`. Set it in a private `web/.env.local` when needed. Never point it at Next.js
itself or expose credentials through public environment variables. Use separate browser profiles for
customer and staff testing.

`npm test` runs native TypeScript/JavaScript regressions. `npm run typecheck:contracts` checks typed
domain contracts. `npm run check` runs formatting, lint, full TypeScript, tests, and the production
build. Use `npm run format` to apply the frontend formatting rules. Keep direct dependency pins and
the reviewed lockfile in agreement.

## Python formatting and lint

Python formatting and linting use the shared settings in `backend/pyproject.toml`. From the
repository root, run:

```sh
python -m ruff format --config backend/pyproject.toml backend scripts
python -m ruff check --config backend/pyproject.toml backend scripts
```

Applied Alembic revisions and SQL migration files retain their reviewed contents. The backend
acceptance stage checks Python formatting without changing files.

## Agents, email, and workers

External generation requires `AI_PROVIDER=openai_compatible`, `AI_API_KEY`, `AI_BASE_URL`, and
`AI_MODEL` in the private backend environment. The provider must support the application's Chat
Completions function-tool protocol. Authorized retrieval and factual fallback remain available with
generation disabled.

Configure SMTP, the encrypted outbox, and the four public email URLs before enabling verification,
recovery, invitations, or email changes. Console email is for local development. Set each URL to the
exact browser origin.

Create the initial super administrator through the explicit bootstrap command with private bootstrap
settings. No accounts, products, or stock are seeded. The email worker, pending-order expiry worker,
and media maintenance commands operate on the configured data. Review the
[deployment runbook](../deploy/local/README.md) before scheduling them or applying cleanup.

## Backend maintenance commands

Activate `backend/.venv` and run these from `backend/`. The Python commands are the entry points;
separate PowerShell launch wrappers are unnecessary.

| Task                                          | Command                                                              |
| --------------------------------------------- | -------------------------------------------------------------------- |
| Create the first super administrator          | `python scripts/bootstrap_super_admin.py`                            |
| Verify ORM/DDL contracts and bootstrap safety | `python scripts/validate_orm_schema.py`                              |
| Verify the configured live schema             | `python scripts/verify_live_schema.py`                               |
| Inspect migrations                            | `python -m alembic current` and `python -m alembic history`          |
| Run the email worker                          | `python -m app.workers.email_outbox_cli` (`--once` for one batch)    |
| Expire due pending orders                     | `python -m app.workers.inventory_reservation_expiry_cli --limit 100` |
| Inspect old email-outbox records              | `python scripts/cleanup_email_outbox.py --retention-days 90`         |
| Inspect expired rate-limit buckets            | `python scripts/cleanup_rate_limit_buckets.py`                       |
| Send an explicit SMTP probe                   | `python scripts/smtp_probe.py RECIPIENT --confirm-send`              |

The two cleanup commands inspect by default; `--apply` performs their documented cleanup. These
commands use the configured database/provider. For migrations use
[the guarded database commands](DATABASE.md); for tests use the canonical acceptance stages below.
The Windows database-acceptance wrapper also remains available.

## Verification

From the root, run the acceptance stages `source`, `backend`, `build`, and `runtime`. Integration
requires a confirmed disposable database. See [testing](TESTING.md) for commands and browser
coverage. For containers, follow the [Compose runbook](../deploy/local/README.md).

When moving App Router pages, run `npx next typegen` before a standalone typecheck to refresh
generated route imports. A production build regenerates them as well. The
[architecture guide](ARCHITECTURE.md) explains workflow locations. Use
[workspace maintenance](MAINTENANCE.md) to archive generated files after checks.
