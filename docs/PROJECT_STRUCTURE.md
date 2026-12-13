# Project structure

| Directory                    | Responsibility                                                                  |
| ---------------------------- | ------------------------------------------------------------------------------- |
| `backend/app/`               | FastAPI endpoints, services, security, repositories, ORM, and workers           |
| `backend/alembic/`           | The complete applied migration chain                                            |
| `backend/scripts/`           | Schema checks, startup smoke, and operational commands                          |
| `backend/tests/`             | Backend regression tests, with opt-in PostgreSQL tests under `integration/`     |
| `web/src/app/`               | Next.js customer and staff pages, layouts, loading states, and error boundaries |
| `web/src/features/`          | Each feature's UI, clients, session and presentation logic together             |
| `web/src/components/`        | Shared forms, tables, dialogs and feedback                                      |
| `web/src/lib/`               | Shared wire validation, resource state, mutation state and route queries        |
| `web/src/styles/`            | Six ordered stylesheets and shared tokens                                       |
| `web/public/`                | Local public assets, including licensed Bootstrap CSS                           |
| `web/tests/`                 | Frontend regression tests and current route inventory                           |
| `database/postgresql/`       | Required schema baseline, validation, and migration reference SQL               |
| `deploy/local/`              | Current Dockerfiles, Compose, gateway configuration, and startup runbook        |
| `scripts/acceptance/`        | Unified checks and isolated browser acceptance                                  |
| `scripts/clean_workspace.py` | Archive generated files outside the project                                     |
| `scripts/backend/`           | Guarded migration creation, upgrades and database acceptance                    |
| `scripts/database/`          | Windows PostgreSQL baseline setup                                               |
| `scripts/release/`           | Publication audit and read-only gateway/hosting smoke                           |
| `docs/`                      | Current guides and the academic LaTeX/PDF report                                |
| `.github/workflows/`         | Source, backend, build, and browser CI                                          |

## Find a feature

| Feature               | Backend service                                                                | Frontend entry                                                          |
| --------------------- | ------------------------------------------------------------------------------ | ----------------------------------------------------------------------- |
| Accounts and sessions | `customer_profile.py`, `sessions.py`, `authentication.py`                      | `src/features/account/`, `src/features/auth/`                           |
| Staff administration  | `staff_administration.py`                                                      | `src/features/staff/team-workspace.tsx`                                 |
| Catalog               | `catalog.py`, `catalog_admin.py`, `catalog_admin_media.py`                     | `src/features/catalog/`, `src/features/catalog/catalog-admin-client.ts` |
| Inventory             | `inventory_writes.py`, `inventory_reporting.py`                                | `src/features/inventory/inventory-panel.tsx`                            |
| Checkout and orders   | `customer_cart.py`, `checkout.py`, `order_management.py`                       | `src/features/cart/`, `src/features/checkout/`, `src/features/orders/`  |
| Delivery              | `delivery_serviceability.py`                                                   | `src/features/orders/order-delivery-client.ts`                          |
| AI assistance         | `customer_assistant.py`, `management_assistant.py`, `assistant_integration.py` | `src/features/assistant/`                                               |
| Support and help      | `support.py`                                                                   | `src/features/support/`, `src/features/support/support-workspace.tsx`   |

Backend services are under `backend/app/services/`. Frontend entries are relative to `web/`.
Migrations and SQL history remain necessary to reproduce the current database and are retained in
full.

## Application layout

```text
backend/app/
  main.py                  # App, middleware, startup logging
  config.py                # Environment settings
  dependencies.py          # Request services and persisted authorization
  errors.py                # Safe errors, cache policy, rollback helpers
  api/                     # One route module per feature, router.py, http.py
  schemas/                 # Public request/response validation
  services/                # Business workflows and transaction ownership
  repositories/            # Scoped database queries
  models/                  # Existing PostgreSQL mappings
  db/                      # Session and shared unit of work
  security/                # Passwords, tokens, permissions, encrypted email
  middleware/              # Request identifiers
  workers/                 # Existing email, expiry and media jobs
web/src/
  app/
    (customer)/            # Public storefront and account entry flows
      (protected)/         # Account, addresses, cart, checkout, orders, support, AI
    manager/               # Staff pages and shared manager layout
    demo/                  # Independent interactive demonstration
  features/                # UI and client code grouped by business feature
    auth/                  # Sessions, providers, login and verification
    catalog/               # Browsing and catalog administration
    cart/                  # Cart and add-to-cart
    checkout/              # Delivery quote and durable checkout retries
    orders/                # Customer history, fulfilment and delivery
    account/               # Profile, addresses and account pages
    inventory/             # Stock reports, receipts and adjustments
    staff/                 # Team, audit and staff security screens
    support/               # Tickets and published help
    assistant/             # Customer and management assistants
    storefront/            # Customer header, footer and chrome
    workspace/             # Staff shell, navigation and dashboard
    demo/                  # Independent demonstration and its styles
  components/              # Shared forms, tables, dialogs and feedback
  lib/                     # Shared validation, state and query helpers
  styles/                  # Six ordered stylesheets
```

Keep a module separate when it owns a real workflow, transaction, security boundary or external
integration. Add queries to the existing feature repository. Avoid interfaces, forwarding services
or one-function files introduced only for symmetry. See [architecture](ARCHITECTURE.md) for workflow
boundaries and [maintenance](MAINTENANCE.md) for generated files and archival rules.
