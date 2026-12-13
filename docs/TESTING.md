# Testing and acceptance

Install backend development dependencies and Node 22.13+. Nginx is required for gateway grammar
checks. Historical source archives and PHP are not test dependencies. Run
`npm ci --prefix web --ignore-scripts --no-audit --no-fund` before the source stage; its helpers use
the locked TypeScript development dependency.

| Stage       | Command from the project root                                                            | Scope                                                                                       |
| ----------- | ---------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------- |
| Source      | `python scripts/acceptance/acceptance.py --stage source`                                 | Frontend regressions, current route/publication audit, gateway grammar, and runner tests    |
| Backend     | `python scripts/acceptance/acceptance.py --stage backend`                                | Complete non-integration backend suite, static ORM/DDL contract, Python lint and formatting |
| Build       | `python scripts/acceptance/acceptance.py --stage build`                                  | Reviewed lockfile, npm installation, formatting, lint, full TypeScript, production build    |
| Runtime     | `python scripts/acceptance/acceptance.py --stage runtime`                                | Actual loopback API startup without database transactions                                   |
| Integration | `python scripts/acceptance/acceptance.py --stage integration`                            | Already migrated, confirmed disposable PostgreSQL database                                  |
| Stack       | `python scripts/acceptance/acceptance.py --stage stack --base-url http://127.0.0.1:8080` | Configured Compose model and read-only gateway smoke                                        |

Use `--json-output <local report path>` to save aggregate results. Evidence reports are local
artifacts and are excluded from the published source. A skipped integration test does not count as
execution evidence.

## PostgreSQL integration

Set `TEST_DATABASE_URL` to a verified disposable test-named PostgreSQL database and set
`CONFIRM_DISPOSABLE_TEST_DATABASE=YES`. Query options are rejected. The integration runner neither
creates nor migrates a database. On Windows, the optional `scripts/backend/acceptance.ps1` validates
the same target, upgrades an already adopted baseline, verifies the live schema, then delegates
backend and integration checks to the canonical runner. Both paths reject skipped integrations.
Never use production records or treat a name check as proof of isolation.

## Production frontend browser checks

After a production build:

```sh
python -m pip install -r scripts/acceptance/browser-requirements.txt
# Required when using Playwright Chromium:
python -m playwright install chromium
python scripts/acceptance/browser_account_flows.py --start-server
```

Windows uses installed Edge by default. Use `--channel chromium` for an installed Playwright
Chromium. The runner accepts a loopback origin, starts and stops only the built frontend, and
intercepts API requests inside the browser. It creates no application records.

Coverage includes owned profile editing, unconfirmed-save recovery, verified email changes, selected
and other-device session revocation, single-request staff/session refresh, staff invitations and
role changes, authentication-event presentation, support-agent restrictions, inventory-role access,
and one-time token confirmation. Mobile checks use 390-pixel layouts. Local Bootstrap must load
while remote fonts are blocked. Optional `--screenshots <directory>` captures synthetic fixture
data. Build CI runs these checks with Chromium.

These fixtures establish frontend behavior. They do not establish live PostgreSQL transactions,
external generation, SMTP delivery, or deployed-container behavior.

## Live workflow acceptance

Run these cases through the production-built frontend and its gateway against intentionally created
disposable records. Use two customers and separate staff browser profiles. Record actual results;
source checks and controlled browser fixtures do not prove a deployed stack works.

| Workflow              | Checks                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| --------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Authentication        | Register, verify, recover/change password, accept an invitation, log in, refresh once after expiry, revoke selected/other sessions, and log out. Reject wrong-role access and revoked permissions. Verify shared-cookie account switches hide the old identity and outstanding responses.                                                                                                                                                                       |
| Profile and addresses | Edit owned data; request and explicitly verify an email change; manage default addresses and successor selection. Test invalid/overposted fields, duplicate/uncovered/ambiguous zones, saved and draft coverage, another customer's IDs, and location changes during checkout.                                                                                                                                                                                  |
| Catalog               | Search, category filters, sort and pagination survive navigation. Draft/unpublished records remain hidden; active ancestry and default-variant requirements hold. Test duplicate/immutable slugs, category cycles and concurrent publication/default changes.                                                                                                                                                                                                   |
| Variants and images   | Validate SKU/barcode, prices, units, package details and fractional flags. Upload allowed image formats within the configured limit; reject unsupported/empty/oversized input. Check alt text, ordering, primary-image successor, authenticated Blob previews and URL revocation. Private storage keys never reach public responses.                                                                                                                            |
| Cart                  | Add, set absolute quantities, remove and clear. Verify integer-only and fractional rules, exact decimal input, fresh server prices, availability changes and empty/blocked quotes. Serialize same-tab writes; separately inspect concurrent tabs. Recover from accepted writes followed by failed reads without inventing totals.                                                                                                                               |
| Checkout              | Revalidate address, delivery fee/minimum/free-delivery threshold, price and stock before submission. A changed quote requires review. Double-click and lost-response retries retain the original payload/key and return one persisted order. Same-tab reload preserves pending metadata; account switch cannot reuse another customer's attempt. Block new orders when required retry storage is unavailable; changed-payload conflicts require reconciliation. |
| Orders and delivery   | Compare receipt, history, tracking and saved address/price/fee snapshots, including after catalog/zone edits. Cancel only pending orders; cancelling a dialog makes no write. Consume FEFO holds once on confirmation; release on pending cancellation/expiry. Test allowed sequential transitions, terminal-state rejection, stale tracking and explicit cash confirmation with one payment record.                                                            |
| Inventory             | Receive, adjust, damage, quarantine and expire authorized batches; inspect movements, alerts and reconciliation. Verify unit precision, reason fields, expiry rules, permissions, FEFO ordering, stock contention and whole-item reservation expiry. Same-key retries create one mutation; changed payloads conflict.                                                                                                                                           |
| Support and help      | Create/reply to owned tickets, manage status/assignment, publish and edit help. Other customers cannot read tickets; internal staff notes remain hidden from customers and unauthorized assistant tools.                                                                                                                                                                                                                                                        |
| Assistants            | Create, reopen, paginate and delete owned conversations; test long threads, malformed IDs and stale/account-switch reads. Validate source links and grounded product/order facts. Exercise disabled provider, grounded generation, timeout, invalid output, injection, quota and uncertainty; never retry writes blindly or permit commerce mutations. Management/support tools retain separate permissions.                                                    |
| Staff and audit       | Invite, resend, change role/status and reject self/last-super-admin lockout. Confirm destructive actions and reconcile uncertain results with one explicit refresh. Revoked sessions/permissions take effect; masked session data and restricted audit details remain private.                                                                                                                                                                                  |
| Operations            | Restart containers without deleting volumes; uploaded media persists. Exercise outbox retries, pending-order expiry, media maintenance, live SMTP/AI, TLS/cookie/origin settings, unavailable readiness, logs without secrets, database/media restore and compatible application rollback.                                                                                                                                                                      |

For every workflow, check default/loading/empty/failed/forbidden states, duplicate submission,
401/403/404/409/422/429/503 handling and lost-response recovery. No UI success or authoritative
price/status comes from a guessed response. Sensitive business responses remain private; access
tokens stay in memory and refresh tokens stay in HttpOnly cookies. Test script-shaped content as
text, without executing it.

Check phone, tablet and desktop widths; 200% zoom; keyboard navigation, modal focus
containment/return, labels, screen-reader announcements, contrast and reduced motion. Compare
current maintained layouts and verify supported old bookmarks and token scrubbing. Do not compare
against retired PHP routes or obsolete milestone counts.

Backend-free hosted modes must return real 503 responses while the isolated demo continues to work
without production API calls. The full-service target must pass real registration, checkout,
ownership and provider journeys independently.

## Regression fixtures and publication

`web/tests/fixtures/routes.json` lists all maintained page entry points. Update it when adding or
retiring a route. Style checks inspect the six current files; source-fragment checks compare code
tokens so formatting is not a contract. Historical stylesheet blacklists and milestone snapshots are
archived outside the project.

`scripts/release/source_audit.py` checks the route inventory and rejects tracked archives, private
environment files, dependency/build directories, and local history. The Git index determines
publication scope when Git metadata exists.

Passing automated checks does not approve production. Complete the
[remaining release gates](ROADMAP.md).
