# Testing and acceptance

Install backend development dependencies and Node 22.13+. Nginx is required for gateway grammar checks. Historical source archives and PHP are not test dependencies.

| Stage | Command from the project root | Scope |
|---|---|---|
| Source | `python scripts/acceptance/acceptance.py --stage source` | Frontend regressions, focused backend tests, current route/publication audit, gateway grammar, and runner tests |
| Backend | `python scripts/acceptance/acceptance.py --stage backend` | Complete non-integration backend suite and static ORM/DDL contract |
| Build | `python scripts/acceptance/acceptance.py --stage build` | Reviewed lockfile, npm installation, lint, full TypeScript, production build |
| Runtime | `python scripts/acceptance/acceptance.py --stage runtime` | Actual loopback API startup without database transactions |
| Integration | `python scripts/acceptance/acceptance.py --stage integration` | Already migrated, confirmed disposable PostgreSQL database |
| Stack | `python scripts/acceptance/acceptance.py --stage stack --base-url http://127.0.0.1:8080` | Configured Compose model and read-only gateway smoke |

Use `--json-output <local report path>` to save aggregate results. Evidence reports are local artifacts and are excluded from the published source. A skipped integration test does not count as execution evidence.

## PostgreSQL integration

Set `TEST_DATABASE_URL` to a verified disposable test-named PostgreSQL database and set `CONFIRM_DISPOSABLE_TEST_DATABASE=YES`. Query options are rejected. The integration runner neither creates nor migrates a database. Never use production records or treat a name check as proof of isolation.

## Production frontend browser checks

After a production build:

```sh
python -m pip install -r scripts/acceptance/browser-requirements.txt
# Required when using Playwright Chromium:
python -m playwright install chromium
python scripts/acceptance/browser_account_flows.py --start-server
```

Windows uses installed Edge by default. Use `--channel chromium` for an installed Playwright Chromium. The runner accepts a loopback origin, starts and stops only the built frontend, and intercepts API requests inside the browser. It creates no application records.

Coverage includes owned profile editing, unconfirmed-save recovery, verified email changes, selected and other-device session revocation, staff invitations and role changes, authentication-event presentation, support-agent restrictions, inventory-role access, and one-time token confirmation. Mobile checks use 390-pixel layouts. Local Bootstrap must load while remote fonts are blocked. Optional `--screenshots <directory>` captures synthetic fixture data. Build CI runs these checks with Chromium.

These fixtures establish frontend behavior. They do not establish live PostgreSQL transactions, external generation, SMTP delivery, or deployed-container behavior.

## Live workflow acceptance

Use the scenarios under `web/e2e/` with intentionally created disposable records. Verify customer registration, session refresh, ownership, cart changes, delivery quotes, same-key COD retry, stock contention, order fulfilment, and explicit cash collection. Verify internal-note privacy, staff permissions, provider fallback, email links, and media persistence.

At mobile, tablet, and desktop widths, check document overflow, usable tables, accessible primary actions, loading/error states, and expired sessions. Check 200% zoom, keyboard navigation, focus return, dialog containment, screen-reader announcements, contrast, and reduced motion. Do not infer accessibility compliance from a source test or screenshot.

## Regression fixtures and publication

`web/tests/fixtures/routes.json` lists all maintained page entry points. Update it when adding or retiring a route. The stylesheet fixture records the active baseline hashes and selectors that must stay absent. Neither fixture opens a historical ZIP.

`scripts/release/source_audit.py` checks the route inventory and rejects tracked archives, private environment files, dependency/build directories, and local history. The Git index determines publication scope when Git metadata exists.

Passing automated checks does not approve production. Complete the [remaining release gates](ROADMAP.md).
