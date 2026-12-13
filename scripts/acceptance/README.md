# Acceptance commands

Run from the project root with backend development dependencies, Node 22.13+, and Nginx installed.
Install the frontend's locked test dependencies first with
`npm ci --prefix web --ignore-scripts --no-audit --no-fund`.

```sh
python scripts/acceptance/acceptance.py --stage source
python scripts/acceptance/acceptance.py --stage backend
python scripts/acceptance/acceptance.py --stage build
python scripts/acceptance/acceptance.py --stage runtime
```

The source stage runs current frontend tests, the route/publication audit, Nginx grammar, and runner
tests. It has no dependency on historical ZIPs or PHP. The backend stage clears inherited database
targets and runs non-integration tests, ORM checks, Python lint and formatting. Applied Alembic
revisions are excluded from formatting. The build stage verifies the committed lockfile before npm
installation, formatting, lint, TypeScript, and production build.

For production frontend behavior, install `browser-requirements.txt`, build `web/`, and run
`python scripts/acceptance/browser_account_flows.py --start-server`. Windows uses Edge; other
platforms use an installed Playwright Chromium. The loopback frontend uses in-browser API fixtures
and creates no application records. CI installs Chromium and runs this check.

The integration stage requires a confirmed disposable, already migrated PostgreSQL database. The
stack stage requires a privately configured deployment and makes read-only HTTP requests. Neither
starts or migrates a database. Reports contain aggregate statuses and exit codes, not arbitrary
application logs or environment values.

Use `--json-output <local report path>` for local evidence. Reports do not grant production
approval. See [testing](../../docs/TESTING.md) and [deployment](../../deploy/local/README.md).
