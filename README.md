# SmartStock

**AI-Powered E-Shopping, AI-Agent Customer Support and Management System**

SmartStock combines a Next.js storefront and staff workspace with a FastAPI backend, PostgreSQL, and
Alembic. Customers browse products, manage a cart, place cash-on-delivery orders, track purchases,
and ask an AI assistant for answers grounded in application records. Staff manage catalog,
inventory, fulfilment, delivery, and customer support.

Try the [interactive Vercel demo](https://smartstock-web-black.vercel.app/demo) for working sample
shopping, staff, delivery, support and simulated-assistant journeys. See the
[demo guide](docs/DEMO.md) for roles, isolation and limitations. Demo data stays in the browser tab
and never changes production records.

## Features

- Product categories, variants, images, stock availability, cart, and delivery quotes.
- Customer-owned COD checkout with retry keys, stock reservations, tracking, and pending-order
  cancellation.
- Customer accounts, verified email changes, password recovery, saved addresses, and device/session
  management.
- Staff invitations, role and account administration, authentication-event history, and
  permission-scoped workspaces.
- Customer AI conversations, management tools, and a support-only agent. Agent tools retrieve
  authorized records; commerce changes use explicit application actions.
- Public support replies, internal staff notes, and published store guidance.

## Start development

Use Python 3.11?3.13 and Node 22.13+. Follow [development setup](docs/DEVELOPMENT.md) for private
configuration, dependencies, and startup. Follow [database setup](docs/DATABASE.md) before running
live transactions. For a local container deployment, use the
[Compose runbook](deploy/local/README.md). No accounts, products, or stock are seeded automatically.

```sh
python scripts/acceptance/acceptance.py --stage source
python scripts/acceptance/acceptance.py --stage backend
python scripts/acceptance/acceptance.py --stage build
```

## Main routes

| Audience            | Routes                                                                                                                                                       |
| ------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Customer            | `/products`, `/cart`, `/checkout`, `/orders`, `/assistant`, `/support`, `/addresses`, `/account`, `/account/security`                                        |
| Staff               | `/manager`, `/manager/products`, `/manager/inventory`, `/manager/orders`, `/manager/delivery`, `/manager/support`, `/manager/knowledge`, `/manager/security` |
| AI assistance       | `/manager/assistant`, `/manager/support-assistant`                                                                                                           |
| Super administrator | `/manager/team`, `/manager/auth-events`                                                                                                                      |

Access depends on the authenticated account and the permissions returned by FastAPI.

## Documentation

| Guide                                                               | Purpose                                                           |
| ------------------------------------------------------------------- | ----------------------------------------------------------------- |
| [Requirements](docs/REQUIREMENTS.md)                                | Product scope and business rules                                  |
| [Academic report](docs/academic/SmartStock-Requirements-Design.pdf) | Requirements, Chen ERD, logical ERD, UML, and DFDs in 20 A4 pages |
| [LaTeX source](docs/academic/SmartStock-Requirements-Design.tex)    | Editable academic report                                          |
| [Architecture](docs/ARCHITECTURE.md)                                | Services, authorization, and data flow                            |
| [Project structure](docs/PROJECT_STRUCTURE.md)                      | Source directories and feature locations                          |
| [Workspace maintenance](docs/MAINTENANCE.md)                        | Generated-file cleanup and archive boundaries                     |
| [API](docs/API.md)                                                  | Endpoint inventory                                                |
| [Database](docs/DATABASE.md)                                        | Baseline, migrations, and integrity checks                        |
| [Design system](docs/DESIGN_SYSTEM.md)                              | Interface standards                                               |
| [Testing](docs/TESTING.md)                                          | Automated checks and live acceptance                              |
| [Deployment](docs/DEPLOYMENT.md)                                    | Configuration and release requirements                            |
| [Vercel hosting](docs/VERCEL_DEPLOYMENT.md)                         | Protected Preview, backend connection, checks and promotion       |
| [Remaining work](docs/ROADMAP.md)                                   | Open release gates                                                |

Superseded plans, implementation records, old acceptance checklists and generated reports are
archived outside the project. They are not required to install, build, test or run the application.
Current workflow checks live in [testing](docs/TESTING.md).

Target-environment PostgreSQL, deployed-stack, provider/email, recovery, and usability acceptance
remain required before a production release.
