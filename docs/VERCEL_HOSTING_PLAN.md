# SmartStock Vercel hosting plan

Planning date: 7 December 2026. This plan covers hosting preparation and deployment acceptance. Hosted PostgreSQL provisioning and live migration execution remain deferred.

Implementation: native Next.js/Vercel configuration, hosted-origin guards, bookmark compatibility, a backend-free protected Preview mode, backend port/proxy controls, worker definitions, configuration preflight, hosting smoke checks and CI profiles are present. Follow the [deployment runbook](VERCEL_DEPLOYMENT.md) for commands. Backend hosting and real service acceptance remain open.

## 1. Target architecture

Use Vercel for the existing Next.js frontend. Run FastAPI and its operational workers on a backend host that supports persistent processes and storage. Keep the current PostgreSQL model and migration chain.

```mermaid
flowchart LR
  Browser --> Web[Vercel: Next.js]
  Web -->|API and media rewrites| API[HTTPS FastAPI service]
  API --> Storage[Persistent image storage]
  API --> Provider[Optional AI provider]
  API --> DB[(PostgreSQL: deferred)]
  Worker[Email and maintenance workers] --> DB
  Worker --> SMTP[SMTP delivery]
```

Browser API calls remain on the frontend origin under `/api/v1/`. Public server-rendered catalog queries use the backend origin directly. Both paths must reach the same intended environment.

Vercel supports FastAPI Functions, but moving the API there would also require adapting persistent image storage and worker operation. A persistent backend service is the lower-change first deployment for this repository. Backend provider selection remains open.

## 2. Environment separation

| Environment | Frontend | Backend and data policy |
|---|---|---|
| Local | Next.js development server | Local configuration and isolated tests |
| Preview | Vercel branch/PR deployment | Protected access; trusted preview backend; no production credentials or data |
| Production | Stable Vercel domain | Production API, storage, workers, and database after acceptance |

Use a stable staging alias when authenticated preview testing begins. Allow only approved origins. Do not allow every `*.vercel.app` deployment to access the API. Test accounts, email destinations, AI usage, and storage must stay separate from production.

Without PostgreSQL, we can verify builds, static assets, responsive layouts, error states, routing, configuration guards, and browser interactions with isolated API fixtures. Persistent login, catalog, stock, orders, support, and conversation workflows remain unverified. Backend-free Preview and explicitly requested frontend-only Production deployments return HTTP 503 without contacting a backend. The preview-only flag remains prohibited in Production; production publication uses its separate explicit frontend-only setting. Connected deployments require a real backend HTTPS origin. Do not invent an API hostname or return fake successful business responses.

## 3. Repository preparation

| Area | Planned work | Acceptance |
|---|---|---|
| `web/config/api-origin.ts` | Keep the local development default; require an explicit HTTPS backend origin for hosted deployments. Reject credentials, paths, query strings, frontend self-targets, and loopback/container-only production targets | Invalid hosted configuration fails clearly instead of silently routing to localhost |
| `web/next.config.ts` | Verify native Vercel Next.js handling and existing API/media rewrites. Preserve Docker support; change standalone output only if verified platform compatibility requires it | Vercel and Docker builds both pass |
| Bookmark compatibility | Serve the existing bridge and script through Next.js/public assets; reproduce `/index.html`, `/manager.html`, and the verification redirect currently handled by Nginx | Existing supported bookmarks work without an open redirect |
| Security and caching | Verify token-page no-referrer headers, private API caching, cookie forwarding, and Origin handling without the local Nginx gateway | Effective HTTPS responses meet the current security contract |
| Environment examples | Document frontend and backend variables separately using placeholders | No credentials enter Git or browser bundles |
| Acceptance tools | Add a Vercel-aware smoke path while preserving the existing Nginx/Compose checks | Checks describe the platform actually tested |
| CI | Keep source, backend, lint, types, build, and isolated browser checks; add production-configuration regression cases | A reviewed commit passes the checks before production promotion |

The current Docker Compose stack is not the Vercel deployment mechanism. Its gateway behavior must be preserved explicitly where the hosted architecture needs it.

## 4. Vercel project settings

Import `nazzmullxd/E-Shop-Assistant` through the GitHub integration.

| Setting | Value |
|---|---|
| Project name | `smartstock-web`, subject to account availability |
| Framework preset | Next.js |
| Root Directory | `web` |
| Install Command | `npm ci` |
| Build Command | `npm run build` |
| Output Directory | Framework default; do not override with `.next/standalone` |
| Node.js | Pin the tested 22.x family in both project settings and package metadata, with patch version meeting the existing 22.13+ requirement |
| Production branch | `main` after the release gate is ready |
| Initial deployment | Protected Preview, with access restrictions verified |
| Frontend variable | `API_INTERNAL_ORIGIN`, set separately for Preview and Production |

Review the platform's supported Node versions before applying the pin. Do not regenerate the dependency lockfile merely to connect Vercel. First validate the existing pins in a clean build.

`API_INTERNAL_ORIGIN` is server-only and must contain an origin such as `https://api.example.com`, without `/api/v1` or a trailing slash. It is used when building rewrites and by server-side catalog requests. Changing it requires a new deployment. Database URLs, JWT secrets, SMTP credentials, and AI-provider keys belong to the backend environment.

Initially release through an explicit reviewed promotion. Automatic deployment of a branch does not prove that separate GitHub CI jobs have passed. Before enabling automatic production releases, establish deployment checks or a protected release process that enforces the gate.

## 5. Backend hosting preparation

Use the existing Python 3.12 container as the starting point. Confirm the selected host's port contract. The current image listens on port 8000; make startup compatible if the host injects `PORT`. Configure trusted proxy handling according to that host, rather than accepting arbitrary forwarded headers.

| Backend configuration | Purpose |
|---|---|
| `APP_ENV=production`, `APP_DEBUG=false` | Production policy and error behavior |
| `CORS_ORIGINS` | Exact approved frontend origins |
| `AUTH_JWT_SECRET_KEY` | Strong signing secret |
| `RATE_LIMIT_ENABLED=true`, `RATE_LIMIT_HMAC_SECRET` | Shared request-abuse protection |
| `EMAIL_DELIVERY_MODE=smtp`, `SMTP_*` | Actual email transport with STARTTLS |
| `EMAIL_OUTBOX_ENABLED=true`, `EMAIL_OUTBOX_ENCRYPTION_KEY` | Encrypted durable email delivery |
| `MEDIA_STORAGE_ROOT` | Absolute persistent image-storage path |
| `AI_PROVIDER`, `AI_API_KEY`, `AI_BASE_URL`, `AI_MODEL` | Optional external generation |
| `DATABASE_URL` | Deferred database connection, stored only on the backend |

The current settings validator requires SMTP, the encrypted outbox, and rate limiting in staging/production. Configure these prerequisites; do not weaken the validator to obtain a successful deployment badge.

Use `/api/v1/health/live` to test process liveness. `/api/v1/health/ready` must continue to report unavailable when the database is unavailable. Do not label the complete application healthy based only on liveness. Readiness is a traffic/release gate once database-backed deployment begins.

## 6. Authentication, domains, and email links

Select one canonical frontend origin. An `example.com` address in this document is a placeholder. Use the initial Vercel hostname for protected evaluation, then attach a custom domain if required.

For each environment set:

| Variable | Frontend destination |
|---|---|
| `EMAIL_VERIFICATION_URL` | `/verify-email` |
| `PASSWORD_RESET_URL` | `/reset-password` |
| `STAFF_INVITATION_URL` | `/accept-staff-invitation` |
| `CUSTOMER_EMAIL_CHANGE_URL` | `/account/verify-email-change` |

Verify that refresh cookies arrive through the frontend origin with the intended path, HttpOnly, Secure, and SameSite settings. Confirm refresh, logout, expiry, and cross-role rejection through Vercel rewrites. Verify Origin enforcement on unsafe requests and ensure authentication responses are not cached publicly.

Email links must use the customer's frontend hostname. Tokens must remain excluded from referrers and application logs. Keep signing and encryption keys stable across deployments; key rotation needs its own session/outbox recovery plan.

## 7. Images and operational workers

The current media service permits uploads up to 5 MiB and stores files on disk. For the first deployment, retain that design on a backend host with a persistent volume and a tested backup. API and media-maintenance processes must access the same storage. Do not place uploaded images in the Vercel frontend filesystem or temporary scratch space.

Test the actual upload path through Vercel against the applicable request/body and timeout limits. A Function upload path and an external rewrite are different paths. If a limit prevents the existing upload contract, choose and implement a consistent smaller UI/API limit or an authenticated object-storage upload and server-validation flow. Object storage also needs retrieval, ownership, deletion, and orphan-cleanup support; it is not just an environment-variable change.

| Worker | Initial operating plan | Verification |
|---|---|---|
| Email outbox | Persistent worker process using `python -m app.workers.email_outbox_cli` | Delivery, retries, lease recovery, backlog, and dead messages |
| Pending COD expiry | Scheduled one-pass `python -m app.workers.inventory_reservation_expiry_cli --limit 100` | Due orders expire and eligible holds release; propose a one-minute interval and confirm it against operational needs |
| Media maintenance | Scheduled `python -m app.workers.media_cleanup` in dry-run mode | Review findings and backups before enabling deletion |

Set bounded job runtimes, overlap protection, and failure alerts. Do not expose unauthenticated HTTP endpoints that trigger maintenance. Worker execution against application records remains deferred until the database environment is ready.

## 8. AI, email, and observability

Keep external generation disabled until provider configuration and cost controls are reviewed. Then verify tool selection, bounded context, answer checking, provider failure, quota enforcement, and source links. Support staff must remain limited to support tools. No browser bundle should contain a provider key. AI usage and persisted conversation checks require the database-backed application.

For SMTP, verify sender identity and DNS with the selected mail service, then exercise verification, password recovery, invitations, and email changes through the actual outbox. Separate queuing, transport acceptance, and inbox delivery evidence.

Preserve request IDs across frontend and API logs. Monitor failed deployments, API error rate/latency, readiness, AI failure/usage, email backlog, worker failures, and storage capacity. Redact authorization headers, cookies, email tokens, provider keys, and unnecessary customer text. Place backend compute and the later database close together; choose frontend function placement with API latency in mind.

## 9. Deployment sequence and acceptance

| Phase | Work | Can proceed without hosted PostgreSQL? | Exit condition |
|---|---|---|---|
| A | Configuration guards, compatibility routes, environment guide, deployment checks | Yes | Reviewed changes and passing local CI-equivalent checks |
| B | Connect Vercel/GitHub; assign backend origin; create a protected preview | Yes, for limited checks | Build, assets, routing, privacy headers, and unavailable-service states verified |
| C | Backend host, persistent storage, SMTP/provider settings, worker definitions | Preparation and limited connectivity only | Infrastructure settings reviewed; liveness and secret placement checked; readiness remains honest |
| D | Hosted database and existing migrations | Deferred | Verified migrated disposable/staging database and executed integration tests |
| E | Complete staging acceptance | No | Live customer/staff journeys, ownership, retries, stock integrity, emails, images, and AI checks pass |
| F | Production domain, release, monitoring, and rollback rehearsal | Requires accepted complete stack | Approved release and verified recovery path |

Before Phase B, run source, backend, build, runtime, and isolated browser acceptance. Before Phase F, execute PostgreSQL integration and actual deployed browser journeys. Check 390-pixel mobile layout, keyboard use, expired sessions, unauthorized access, image upload boundaries, provider failure, and uncertain checkout responses.

A useful limited preview is not a production-ready shop. PostgreSQL provisioning remains outside the current preparation work, but its acceptance gate cannot be skipped for release.

## 10. Release, rollback, and budget

Record the frontend deployment ID, backend image/source revision, environment, and migration revision for each release. Preserve a tested compatible frontend/backend pair. Redeploy when a backend-origin rewrite changes. Rehearse restoration of database and media backups before launch. Frontend rollback does not undo orders, stock changes, database migrations, or delivered emails.

Budget separately for Vercel, backend compute, persistent storage, worker execution, SMTP, AI usage, domain/DNS, and the deferred database. Set available spending alerts and provider limits before enabling real traffic. Check Vercel plan suitability: Hobby is for personal, non-commercial use; an operating commercial shop needs an appropriate plan. No fixed monthly estimate is reliable until usage and providers are selected.

External inputs needed for execution are the Vercel account/project access, backend host and HTTPS origin, canonical frontend domain, mail/provider configuration, and the eventual database connection. No secrets should be placed in the plan, repository, or chat.

## Official references

- [Next.js on Vercel](https://vercel.com/docs/frameworks/full-stack/nextjs)
- [Build and root-directory settings](https://vercel.com/docs/builds/configure-a-build)
- [Supported Node.js versions](https://vercel.com/docs/functions/runtimes/node-js/node-js-versions)
- [External rewrites](https://vercel.com/docs/routing/rewrites)
- [Environment variables](https://vercel.com/docs/environment-variables)
- [FastAPI on Vercel](https://vercel.com/docs/frameworks/backend/fastapi)
- [Runtime filesystem behavior](https://vercel.com/docs/functions/runtimes)
- [Function limits](https://vercel.com/docs/functions/limitations)
- [Hobby plan scope](https://vercel.com/docs/plans/hobby)
