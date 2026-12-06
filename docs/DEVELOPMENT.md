# Development

Use Python 3.11?3.13 and Node 22.13+. PostgreSQL is required for persistent application workflows. Keep configuration private. The committed examples contain placeholders only.

## Backend

From the repository root:

```sh
cd backend
python -m venv .venv
# Unix: source .venv/bin/activate
# PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

Copy `backend/.env.example` to `backend/.env`. Configure the database URL, JWT secret, and exact browser origin. Follow [database setup](DATABASE.md) before live transactions. From `backend/`, start the API with:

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

Open `http://localhost:3000`. The server-only `API_INTERNAL_ORIGIN` defaults to `http://127.0.0.1:8000`. Set it in a private `web/.env.local` when needed. Never point it at Next.js itself or expose credentials through public environment variables. Use separate browser profiles for customer and staff testing.

`npm test` runs native TypeScript/JavaScript regressions. `npm run typecheck:contracts` checks typed domain contracts. `npm run check` runs lint, full TypeScript, tests, and the production build. Keep direct dependency pins and the reviewed lockfile in agreement.

## Agents, email, and workers

External generation requires `AI_PROVIDER=openai_compatible`, `AI_API_KEY`, `AI_BASE_URL`, and `AI_MODEL` in the private backend environment. The provider must support the application's Chat Completions function-tool protocol. Authorized retrieval and factual fallback remain available with generation disabled.

Configure SMTP, the encrypted outbox, and the four public email URLs before enabling verification, recovery, invitations, or email changes. Console email is for local development. Set each URL to the exact browser origin.

Create the initial super administrator through the explicit bootstrap command with private bootstrap settings. No accounts, products, or stock are seeded. The email worker, pending-order expiry worker, and media maintenance commands operate on the configured data. Review the [deployment runbook](../deploy/local/README.md) before scheduling them or applying cleanup.

## Verification

From the root, run the acceptance stages `source`, `backend`, `build`, and `runtime`. Integration requires a confirmed disposable database. See [testing](TESTING.md) for commands and browser coverage. For containers, follow the [Compose runbook](../deploy/local/README.md).
