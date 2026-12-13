# Frontend

Next.js App Router, React and TypeScript. Use Node 22.13+ in the pinned 22.x family.

```sh
npm ci
npm run dev
```

## Source layout

| Location                  | Responsibility                                                                    |
| ------------------------- | --------------------------------------------------------------------------------- |
| `src/app/`                | URLs, layouts, loading states and error boundaries                                |
| `src/features/<feature>/` | The feature's components, API clients and state/controllers together              |
| `src/components/`         | Shared forms, tables, dialogs and feedback                                        |
| `src/lib/`                | Shared wire validation, resource/mutation state and safe route queries            |
| `src/styles/`             | Six ordered global stylesheets; the isolated demo owns its own stylesheet         |
| `public/`                 | Licensed assets and the maintained bookmark bridge                                |
| `api-origin.ts`           | Server-only backend origin configuration used by Next.js and server catalog reads |
| `tests/`                  | Behavior, wire-contract, route, style and hosting checks                          |

For example, `/cart` renders `features/cart/cart-panel.tsx`, which calls
`features/cart/cart-client.ts` through `features/auth/customer-session.ts`.
For stock changes, read `features/inventory/inventory-panel.tsx` and its adjacent
`inventory-client.ts`. Shared controls import from `components/`; shared state and
validation import from `lib/`. No additional service/provider layer is required.

The public bookmark assets are source files, with one maintained copy each.
They are served directly; no preparation script or prebuild copy step is needed.

## Checks

`npm test` runs native TypeScript/JavaScript regressions. `npm run typecheck` checks
the complete application; `npm run typecheck:contracts` checks feature/domain modules
without server-only configuration. `npm run check` runs formatting, lint, types, tests and build.
After moving pages, `npx next typegen` refreshes generated route imports.

Run `npm run format` to apply the shared formatting rules, or `npm run format:check`
to check them without changing files. Prettier is a development dependency; it is
not shipped to the browser. Generated files and licensed vendor assets are excluded.
Lint also requires separate variable declarations and braces around multiline
control flow so that validation and session transitions remain easy to follow.

Browser journeys and the current manual matrix are in [testing](../docs/TESTING.md).
See [development](../docs/DEVELOPMENT.md) for backend configuration and
[maintenance](../docs/MAINTENANCE.md) for generated-file cleanup. Old plans,
stylesheet snapshots and numbered milestone records are outside the active project.
