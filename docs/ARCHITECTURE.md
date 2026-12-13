# Architecture

SmartStock uses Next.js App Router, React and TypeScript for the interface. FastAPI owns
authentication, authorization, application services, and transactions. SQLAlchemy repositories
access PostgreSQL through a request-scoped unit of work. Alembic maintains the schema.

```mermaid
flowchart LR
  Browser --> Gateway[Nginx same-origin gateway]
  Gateway --> Web[Next.js storefront and staff routes]
  Gateway --> API[FastAPI]
  Web --> API
  API --> DB[(PostgreSQL)]
  API --> Media[Private media]
  API --> Provider[Optional AI provider]
  Workers[Operational workers] --> DB
  Workers --> SMTP[SMTP service]
```

## Application boundaries

HTTP endpoints validate input and resolve a session-backed principal. Services re-read the active
actor where required, check effective permissions, enforce ownership, and own transaction
boundaries. Repositories perform scoped queries. The browser never supplies authoritative prices,
stock totals, ownership, or role grants.

Checkout validates the cart and delivery serviceability, locks the relevant records, stages the
order and FEFO holds, and commits atomically. Retry keys reconcile lost responses. Confirmation
consumes holds once. Pending cancellation and expiry release holds. COD delivery requires explicit
cash confirmation.

## AI assistance

Customer tools read the active catalog, published help, and customer-owned orders. Management tools
read inventory alerts, order queues, and support requests. The support-agent endpoint allows only
the support queue. Each tool reuses an authorized application service. Model-supplied names and
arguments cannot select arbitrary functions or another account's records.

AI generation uses bounded source records and redacted context. Invalid plans select application
routing. Provider failures and unsupported answers use a factual fallback. Customer exchanges
persist as conversations. Operational requests record run and tool metadata. Provider credentials
stay on the server. Agents do not write commerce records.

## Support and account security

Public replies and internal notes have separate visibility checks. Published help uses the
knowledge-article repository. Customer email changes require a password and a one-time verification
token. Staff choose passwords through invitations. Session history exposes masked network
information. Role changes and deactivation revoke affected sessions. Staff and authentication-event
administration require super-administrator access.

## Source locations

| Layer                               | Location                                                   |
| ----------------------------------- | ---------------------------------------------------------- |
| Routes and layouts                  | `web/src/app/`                                             |
| Feature UI, clients and sessions    | `web/src/features/`                                        |
| Shared interface controls           | `web/src/components/`                                      |
| Shared validation and state helpers | `web/src/lib/`                                             |
| Styles and local assets             | `web/src/styles/`, `web/public/`                           |
| HTTP endpoints                      | `backend/app/api/`                                         |
| Validation and authorization        | `backend/app/schemas/`, `dependencies.py`, `security/`     |
| Domain and persistence              | `backend/app/services/`, `repositories/`, `models/`, `db/` |
| Operational workers                 | `backend/app/workers/`                                     |

The small bookmark bridge in `web/public/` remains active runtime code. Archived static storefront
and PHP source are not runtime dependencies.

## Following a workflow

For a request, read `api/<feature>.py`, its service in `services/`, then the specific repository
query. `dependencies.py` constructs those concrete services and resolves persisted principals.
`config.py` loads settings; `errors.py` owns safe error responses, the private-cache policy and
rollback helpers.

Customer login calls `LoginService` directly: look up the customer by email, verify or upgrade the
password, create the persisted session and token history, then commit. Staff login follows the same
code with a staff username and role check. Refresh rotation and revocation remain in their dedicated
workflows. `security/` retains cryptography and permission rules; it does not add another
credential-authentication service.

`services/checkout.py` owns atomic checkout; `order_management.py` owns subsequent order transitions
and delivery. Both assistant services use `assistant_integration.py` for the provider protocol,
transport and shared safety filters. Their authorized retrieval and answer validation remain
feature-specific.

Customer and staff controllers live together under `web/src/features/auth/` and share HTTP
transport. The `(customer)/(protected)` layout applies `CustomerGuard` once; public verification
pages remain outside it. API ownership and authorization are still enforced on the server. Manager
navigation, permissions and page metadata come from one list in `workspace-access.ts`; dashboard
projections live in `dashboard.ts`. `useResource` performs one awaited refresh and rejects stale
reads.
