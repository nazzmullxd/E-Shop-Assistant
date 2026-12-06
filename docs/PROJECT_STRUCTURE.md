# Project structure

| Directory | Responsibility |
|---|---|
| `backend/app/` | FastAPI endpoints, services, security, repositories, ORM, and workers |
| `backend/alembic/` | The complete applied migration chain |
| `backend/scripts/` | Schema checks, startup smoke, and operational commands |
| `backend/tests/` | Backend regression tests, with opt-in PostgreSQL tests under `integration/` |
| `web/src/app/` | Next.js customer and staff pages, layouts, loading states, and error boundaries |
| `web/src/components/` | Customer, manager, catalog, and shared interface components |
| `web/src/lib/` | Session controllers, typed API clients, and presentation helpers |
| `web/src/styles/` | Six ordered stylesheets and shared tokens |
| `web/public/` | Local public assets, including licensed Bootstrap CSS |
| `web/compatibility/` | The maintained bookmark bridge |
| `web/tests/` | Frontend regression tests and current route/style fixtures |
| `web/e2e/` | Live workflow acceptance scenarios |
| `database/postgresql/` | Required schema baseline, validation, and migration reference SQL |
| `deploy/local/` | Current Dockerfiles, Compose, gateway configuration, and startup runbook |
| `scripts/acceptance/` | Unified checks and isolated browser acceptance |
| `scripts/backend/` | Backend development and maintenance wrappers |
| `scripts/database/` | Baseline setup and static SQL validation |
| `scripts/release/` | Publication audit, deployment preflight, and read-only gateway smoke |
| `docs/` | Current guides and the academic LaTeX/PDF report |
| `.github/workflows/` | Source, backend, build, and browser CI |

## Find a feature

| Feature | Backend service | Frontend entry |
|---|---|---|
| Accounts and sessions | `customer_profile.py`, `sessions.py`, `authentication.py` | `src/lib/account/`, `src/lib/auth/` |
| Staff administration | `staff_administration.py` | `src/components/manager/team-workspace.tsx` |
| Catalog | `catalog.py`, `catalog_admin.py`, `catalog_admin_media.py` | `src/lib/catalog/`, `src/lib/manager/catalog-admin-client.ts` |
| Inventory | `inventory_writes.py`, `inventory_reporting.py` | `src/components/manager/inventory-panel.tsx` |
| Checkout and orders | `customer_cart.py`, `order_management.py` | `src/lib/cart/`, `src/lib/checkout/`, `src/lib/orders/` |
| Delivery | `delivery_serviceability.py` | `src/lib/manager/order-delivery-client.ts` |
| AI assistance | `customer_assistant.py`, `management_assistant.py` | `src/lib/assistant/` |
| Support and help | `support.py` | `src/lib/support/`, `src/components/shared/support-workspace.tsx` |

Backend services are under `backend/app/services/`. Frontend entries are relative to `web/`. Migrations and SQL history remain necessary to reproduce the current database and are retained in full.
