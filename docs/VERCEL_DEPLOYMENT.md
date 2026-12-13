# SmartStock on Vercel

Vercel serves Next.js. FastAPI, persistent media and workers run on a separate backend host. The
PostgreSQL schema and migration chain are preserved; provisioning is deferred.

## Project settings

| Setting          | Value                                                   |
| ---------------- | ------------------------------------------------------- |
| Project/team     | `smartstock-web` / `safarill` (Safarill)                |
| Repository       | `nazzmullxd/E-Shop-Assistant`                           |
| Root Directory   | `web`                                                   |
| Framework        | Next.js                                                 |
| Node             | 22.x, at least 22.13                                    |
| Install/build    | `npm ci` / `npm run build`                              |
| Output Directory | Next.js default                                         |
| Targets          | Protected Preview and explicit frontend-only Production |

`web/vercel.json` defines native framework commands. Git deployments stay disabled until complete
staging acceptance passes. A push must not publish an unfinished shop. Keep Deployment Protection
enabled and use authenticated tooling for review.

Next's standalone output remains for Docker and local acceptance. Vercel uses its native Next.js
adapter. Docker now includes `public/`. `predev` and `prebuild` copy maintained bookmark assets into
public files so old links work without Nginx.

## Preview without a backend

Set `SMARTSTOCK_PREVIEW_ONLY=1` in **Preview only** and leave `API_INTERNAL_ORIGIN` unset. A visible
preview notice explains the unavailable services. Catalog requests fail as unavailable. `/api/v1/*`
and `/media/*` return HTTP 503 with private, non-cacheable error responses. No synthetic catalog,
login or order success is returned.

This requires `VERCEL=1` and `VERCEL_ENV=preview`. Production and local builds reject the mode.
Never copy this flag to Production to bypass release prerequisites.

For an explicitly requested **frontend-only Production publication**, set
`SMARTSTOCK_FRONTEND_ONLY=1` in Production and leave both `SMARTSTOCK_PREVIEW_ONLY` and
`API_INTERNAL_ORIGIN` unset. The actual interface is published with a service-setup notice. All
API/media requests still return HTTP 503; accounts, commerce and AI services remain unavailable.
This publishes the frontend, not a ready business system. Both unavailable-backend modes are tested
in CI and remain excluded from search indexing.

The dedicated `/demo` route works in either profile without a backend. It uses isolated sample data,
role-specific workspaces and clearly labeled simulated actions. See the [demo guide](DEMO.md). The
live API namespace continues to return HTTP 503 until an actual backend is connected.

A new project's first deployment may be assigned to Production by the CLI. A staged maintenance-only
Build Output deployment can initialize the project with `--skip-domain` before creating Preview
deployments. The SmartStock frontend is then built and tested separately. The maintenance artifact
has no accounts, commerce or provider access.

## Connect a real backend

1. Remove `SMARTSTOCK_PREVIEW_ONLY` and `SMARTSTOCK_FRONTEND_ONLY` from the intended environment.
2. Set server-only `API_INTERNAL_ORIGIN` to the actual HTTPS backend origin without a trailing
   slash, credentials, query or `/api/v1` suffix. Hosted builds reject missing origins, IP literals,
   private hostnames, HTTP and known frontend self-targets.
3. Set optional `APP_PUBLIC_ORIGIN` to the canonical frontend HTTPS origin for a custom domain.
   Generated Vercel frontend hostnames are checked automatically.
4. Set backend `CORS_ORIGINS` to exact approved frontend origins. Keep previews isolated from
   production records and secrets; do not allow all `*.vercel.app` URLs.
5. Set the four backend email URLs to that frontend's `/verify-email`, `/reset-password`,
   `/accept-staff-invitation`, and `/account/verify-email-change`.
6. Create a new deployment. Rewrites are compiled at build time, so changing the backend origin
   requires redeployment.

Backend credentials never use `NEXT_PUBLIC_`. API/media rewrites run before the unavailable-service
fallback routes when a backend is configured. See the [backend runbook](../deploy/hosted/README.md)
for containers, storage and workers.

## Validation and deployment

Normal local/Docker builds retain HTTP/private-DNS backend support:

```sh
python scripts/acceptance/acceptance.py --stage source
python scripts/acceptance/acceptance.py --stage backend
python scripts/acceptance/acceptance.py --stage runtime
python scripts/acceptance/acceptance.py --stage build
python scripts/acceptance/browser_account_flows.py --start-server
```

For a backend-free Preview build, set `VERCEL=1`, `VERCEL_ENV=preview` and
`SMARTSTOCK_PREVIEW_ONLY=1` in the build process, and unset `API_INTERNAL_ORIGIN`:

```sh
cd web
npm run build
cd ..
python scripts/acceptance/browser_hosting.py --start-server --preview-only
```

This browser check exercises actual 503 responses, bookmark allowlists, token URL removal and mobile
overflow. Local HTTP checks verify 20 asset, privacy, redirect and API contracts. The existing
account-flow browser tests use isolated API fixtures; they do not prove live database behavior. Both
build profiles run in CI.

Before deploying from the repository root, verify the target and commit:

```sh
vercel whoami --format json
vercel project inspect --non-interactive
git rev-parse HEAD
git status --short
vercel deploy --target preview
```

Use the returned immutable URL for the read-only hosting smoke:

```sh
python scripts/release/smoke_vercel.py --base-url https://DEPLOYMENT.vercel.app \
  --vercel-cli /path/to/vercel --expect-backend-unavailable
```

The CLI supplies protection access. The smoke does not follow external redirects or print
cookies/tokens. Without the unavailable flag, backend liveness, readiness and anonymous
record-access denial must pass. Its output always records that database business workflows were not
exercised.

For protected-browser checks, use `vercel env run --help` to inject the linked project's short-lived
development OIDC token into
`python scripts/acceptance/browser_hosting.py --base-url https://DEPLOYMENT.vercel.app --preview-only --protected`.
The script sends that token only to the exact deployment origin. Do not disable protection or
publish authentication state.

## Full-service production and rollback

Complete real backend hosting, database migrations/integration tests, volume backup and restore,
SMTP delivery, AI budgets, image-upload transport tests, stock/order concurrency checks, and
deployed customer/staff journeys before production. Configure provider alerts/spending controls and
check the hosting plan's commercial suitability.

Stage a production build with `vercel deploy --prod --skip-domain`. Test that build with accepted
production configuration, then promote the same deployment using `vercel promote DEPLOYMENT_URL`.
Keep a compatible backend image available. `vercel rollback` restores the frontend, not backend
data.

Enable automatic Git production releases only after deployment checks enforce the complete gate.
Re-enabling `git.deploymentEnabled` is a separate release-policy change.
