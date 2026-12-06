# Architecture

SmartStock uses Next.js App Router, React and TypeScript for the interface. FastAPI owns authentication, authorization, application services, and transactions. SQLAlchemy repositories access PostgreSQL through a request-scoped unit of work. Alembic maintains the schema.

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

HTTP endpoints validate input and resolve a session-backed principal. Services re-read the active actor where required, check effective permissions, enforce ownership, and own transaction boundaries. Repositories perform scoped queries. The browser never supplies authoritative prices, stock totals, ownership, or role grants.

Checkout validates the cart and delivery serviceability, locks the relevant records, stages the order and FEFO holds, and commits atomically. Retry keys reconcile lost responses. Confirmation consumes holds once. Pending cancellation and expiry release holds. COD delivery requires explicit cash confirmation.

## AI assistance

Customer tools read the active catalog, published help, and customer-owned orders. Management tools read inventory alerts, order queues, and support requests. The support-agent endpoint allows only the support queue. Each tool reuses an authorized application service. Model-supplied names and arguments cannot select arbitrary functions or another account's records.

AI generation uses bounded source records and redacted context. Invalid plans select application routing. Provider failures and unsupported answers use a factual fallback. Customer exchanges persist as conversations. Operational requests record run and tool metadata. Provider credentials stay on the server. Agents do not write commerce records.

## Support and account security

Public replies and internal notes have separate visibility checks. Published help uses the knowledge-article repository. Customer email changes require a password and a one-time verification token. Staff choose passwords through invitations. Session history exposes masked network information. Role changes and deactivation revoke affected sessions. Staff and authentication-event administration require super-administrator access.

## Source locations

| Layer | Location |
|---|---|
| Routes and layouts | `web/src/app/` |
| Interface components | `web/src/components/` |
| Typed clients and session controllers | `web/src/lib/` |
| Styles and local assets | `web/src/styles/`, `web/public/` |
| HTTP endpoints | `backend/app/api/v1/` |
| Validation and authorization | `backend/app/schemas/`, `dependencies/`, `security/` |
| Domain and persistence | `backend/app/services/`, `repositories/`, `models/`, `db/` |
| Operational workers | `backend/app/workers/` |

The small bookmark bridge in `web/compatibility/` remains active runtime code. Archived static storefront and PHP source are not runtime dependencies.
