# Requirements

SmartStock provides a Next.js grocery storefront and staff workspace, a FastAPI backend, and
PostgreSQL persistence. The requirements below describe the supported application and its release
criteria.

## Product goal

A demonstrable grocery e-commerce assistant that lets a customer browse a real product catalog,
maintain a cart, place a cash-on-delivery order, follow that order, and receive catalog-grounded AI
shopping help. Managers perform the basic catalog, inventory and order actions needed to support
that journey. An MVP is **not** a complete retail operations suite.

## Core user stories

1. As a customer, I can register/sign in, browse categories and products, open product details,
   choose a variant and save a quantity in my cart.
2. As a customer, I see up-to-date BDT prices and warnings for inactive or unavailable products.
3. As a customer, I can select my own serviceable address and submit an idempotent COD checkout.
4. As a customer, I can view only my own order history/details and cancel an order while it is
   pending.
5. As a manager, I can confirm an order, prepare it, dispatch it and mark delivery after explicitly
   confirming COD cash collection.
6. As a customer, I can ask the assistant for product suggestions, product information and the
   current status of **my** orders.
7. As an operator, I can stand up the demo with documented configuration and prove core security and
   transaction behavior.

## Supported features

- Existing authentication and customer account, saved address and coverage foundations.
- Customer profile and verified email-change screens, customer and staff session management, staff
  invitation acceptance, and super-administrator staff and authentication-event screens.
- Product/category catalog, variants, product image retrieval and essential manager maintenance.
- Cart CRUD and quote, server-side prices, quantity/stock validation.
- COD checkout, durable retry safety and transactional stock allocation.
- Customer-owned order history/details, pending-only cancellation, manager fulfillment progression,
  FEFO consumption/release and stale pending COD expiry.
- Basic delivery/tracking using the existing zone and order-status history; no slots or route
  optimization.
- Customer AI recommendations/FAQs/own-order lookup with authorization and fail-safe behavior.
- Management AI assistance for stock alerts, order queues, and customer support, using
  permission-checked read tools.
- A support-staff AI agent limited to the support queue, with a separate permission and endpoint.
- Customer support requests, public replies, internal staff notes, status tracking, and
  published-help administration.
- Customer and staff interfaces under `web/`, including role-specific navigation, loading/error
  states and the independent browser demo.
- Meaningful automated tests and at least one disposable PostgreSQL-backed end-to-end acceptance
  pass before release.

## Explicit exclusions

- Payment gateway, online collections, chargebacks, full refunds and payment reconciliation (MVP:
  cash on delivery only; cash collection is explicitly acknowledged by a manager at delivery).
- Coupon/discount engine and coupon CRUD (existing schema contracts do not provide working coupon
  features).
- Delivery slots, driver routes, warehouse optimization and SLA scheduling.
- Support attachments, multi-channel ticket ingestion, and automated external communications.
- Autonomous commerce write tools, approval queues and advanced management analytics.
- Retail enterprise integrations, high-scale performance targets, production migration of all legacy
  MySQL data.

## Release gates

- Never infer ownership from browser-selected user ID or writable JWT claims; session-backed
  principal only.
- Product, quantity, stock and delivery totals validated server-side at checkout.
- Rollback on order/inventory failures; replay-resistant checkout; no duplicate order on retry.
- Confirmation consumes FEFO holds exactly once; cancellation/expiry releases holds without
  fictitious physical stock restoration.
- Delivered COD orders are marked paid only after explicit manager cash-collection confirmation.
- Refuse checkout for unsupported delivery or unavailable stock; no assumptions about unconfigured
  zones. Delivery fee is calculated from the active configured zone under lock and stored in the
  order snapshot; later fee changes must not mutate existing orders. Tracking is owner-scoped and
  exposes only order status events.
- AI suggestions are informational; the system is authoritative for prices, inventory and order
  status. The customer assistant uses active catalog and published FAQ records, and order lookups
  are scoped to the authenticated customer. The optional external provider is disabled by default;
  deterministic grounded fallback works without it. The assistant has no write-capable commerce
  tools. Conversation history, prompt-injection/output validation and cost/abuse controls are
  implemented in the assistant services.
- No secrets, other customers' records, internal file-storage keys or staff-only data in customer
  responses.
- All critical API tests pass, live PostgreSQL locking/migration tests run, and at least one browser
  checkout is demonstrated. If any gate remains open, report the MVP as **not yet release
  accepted**.

## Interaction requirements

Purchase intent restored after login without automatically adding items; inline checkout address
editor and fresh quote; customer order tracking and cancellation reconciliation; read-only assistant
conversation workspace; manager catalog, inventory, order and delivery screens. Sensitive actions
require confirmation and successful server responses.
