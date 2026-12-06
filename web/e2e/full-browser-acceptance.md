# N14 â€” live end-to-end acceptance on an isolated disposable stack (not yet executed)

Do not mark a case PASS unless tested in the **running Next.js build through the Nginx gateway**, with FastAPI and real PostgreSQL. Take notes/screenshots for failures and redact customer IDs, access tokens, cookies and actual personal data. Do not use the production database or permanent customer accounts. Create only intentional disposable records; no project seed/demo script.

## Set up and environment gates

- [ ] `npm ci`, lint, typecheck, Next production build and 166+ migration source tests pass using the reviewed lockfile.
- [ ] `docker compose config -q`, image builds and service health checks pass; `alembic current` reports `0012_customer_ai_conversations`, and `verify_live_schema.py` succeeds.
- [ ] Database is disposable; media volume is separate/persistent. Backend CORS and Auth refresh-cookie policy use the exact public gateway origin; no authentication token appears in localStorage/sessionStorage.
- [ ] `scripts/release/smoke_next.py` passes for the gateway origin, including `/api/v1`, anonymous authorization denial, Next static assets, and legacy bookmark bridge.

## Customer journey and reconciliation

- [ ] Create a new customer with an intentional test email; complete or deliberately document the disabled email-verification mode. Login, refresh the page, expire access token, verify exactly one refresh and logout. Customer routes fail closed when staff is logged in, and vice versa (use separate profiles).
- [ ] Real categories and published products appear in `/` and `/products`; category/search/sort/page query state survives navigation. Unpublished products do not display. Unit/variant selection reflects the actual product and stock response.
- [ ] Add, modify and remove cart items; reject unavailable stock and invalid fractional/whole-unit quantities. Confirm all prices, totals and availability come from FastAPI.
- [ ] Create/edit/default/delete owned addresses, including an unserviceable zone. Verify delivery fee and minimum thresholds originate from server quote and a cached quote cannot silently bypass eligibility.
- [ ] Using an intentional disposable order, place COD checkout with a recorded `Idempotency-Key`; replay the exact same key/request after a simulated lost response. Confirm a **single** order and single reservation and no duplicate payment records. Order totals/fee match saved checkout snapshot.
- [ ] Confirm order history, detail and tracking from a second browser profile. Another customer cannot retrieve the first account's records (identical generic missing/unauthorized response).
- [ ] Submit, reopen and delete assistant conversations; disabled AI yields the documented backend fallback. Verify ownership isolation, no provider key leaks and rate-limit/network handling.

## Manager journey and cross-role integrity

- [ ] Manager login has the correct permissions; unauthorized staff and customer accounts cannot access privileged API actions. Permission revocation is reflected after session refresh/relogin.
- [ ] Create and edit categories, products, variants, default variant and images (JPEG/PNG/WebP within upload limits). Confirm private storage keys do not reach catalog responses and media URLs work behind gateway. Restart all app containers (not volumes) and verify media still exists.
- [ ] Receive stock in an actual batch; adjust/damage/quarantine/expire stock as authorized; inspect movement ledger, alerts, reconciliation and FEFO eligibility. Confirm duplicate same-key stock mutation is not double-applied.
- [ ] Manager confirms/processes/packs/dispatches a held COD order using only supported sequential transitions; customer sees the same status history. Cancellation succeeds only for pending orders and releases eligible reservations as designed.
- [ ] Complete delivery with explicit physical-cash confirmation. Verify one backend payment transaction and the correct paid amount/status; missing cash confirmation cannot mark COD paid.
- [ ] Change delivery zone fee after an order is placed and compare the order's saved historic fee/total before and after. Current quotes should reflect current zone settings, old orders must not.
- [ ] Exercise two-connection reservation/checkout contention, stock shortage, concurrent order updates and expired holds on disposable PostgreSQL, documenting exact backend results.

## Browser parity, operations and rollback

- [ ] Compare original static SmartStock to Next.js at desktop, tablet and mobile widths for all current routes in `web/tests/fixtures/routes.json`; inspect CSS, focus/keyboard navigation, semantic errors, responsive manager menus and images. Log screenshots and differences.
- [ ] Test legacy `index.html#/products/...`, `index.html#/orders/...`, `manager.html#/orders` bookmarks; invalid hash falls back to home without external redirect.
- [ ] Test production-built bundles without browser-console errors, failed network requests or third-party CDN failures. Test cold start, API not-ready, restart and explicit gateway/readiness failures.
- [ ] Inspect actual `Set-Cookie` security attributes (HttpOnly, SameSite, Secure when HTTPS), Origin enforcement, no CORS wildcard, no exposed credentials, rate limiting and logs without secrets.
- [ ] Rehearse application-image rollback to a tested compatible revision. Verify database and media volumes remain intact, and verify restoring the current release is reversible.
- [ ] Before any public release: verify HTTPS proxy, backups and **restoration**, operational metrics/alerts, media durability, external SMTP/email flows if enabled, and external AI keys/quotas if enabled.

**Outcome in this deliverable: NOT EXECUTED â€” NO-GO.** This file is a repeatable execution checklist, not a recorded pass or a claim of end-to-end test completion.
