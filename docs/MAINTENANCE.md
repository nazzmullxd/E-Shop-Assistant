# Workspace maintenance

Keep active source, tests, configuration templates, dependency lockfiles, database
baseline/revisions, licensed assets and the academic source/PDF in the project. Superseded plans,
implementation records, old checklist copies and generated test reports belong in a local archive
outside the repository.

## Archive generated files

From the project root:

```sh
python scripts/clean_workspace.py --dry-run
python scripts/clean_workspace.py
```

The default archive is a timestamped folder under the sibling `eShop-Assistant-archives/` directory.
`--archive-dir PATH` selects a new directory outside the project. The command preserves relative
paths and writes a file/size/ SHA-256 manifest. Existing destinations are never overwritten. To
restore a file, copy its recorded relative path from the archive back into the project.

Cleanup moves Python bytecode, test/lint/type caches, Next.js output, coverage, local `reports/`. It
removes empty retired package directories. After cleaning build output, run `npm run build` before
`npm start`. Bookmark assets are maintained source under `web/public/` and remain in place.

Installed dependencies (`node_modules`, `.venv`), Git metadata, private `.env` settings, Vercel
project linkage and uploaded media stay in place. Only the disposable `web/node_modules/.cache`
subdirectory is archived. Those preserved files are active local state. Migration history and SQL
references remain necessary for upgrades and ORM/schema validation and must not be archived as
obsolete milestones.

## Keeping the source understandable

Read a feature's route, service and repository query in that order. Use concrete imports from the
owning module. Keep a separate module only for a real workflow, transaction, security boundary or
external integration. Preserve server-side ownership, validation, exact money/quantity handling and
durable retry behavior.

Use [testing](TESTING.md) as the current acceptance matrix and [deployment](DEPLOYMENT.md) as the
deployment entry point. Update those guides when behavior changes instead of adding numbered
milestone copies. Generated caches will recur during development; run cleanup after checks when
preparing a clean project handover.
