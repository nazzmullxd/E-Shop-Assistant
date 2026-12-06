# Design system

UI01â€“UI14, Tier 1 and S03 source-implemented. Six ordered stylesheets are imported from `web/src/app/layout.tsx`:

| File | Responsibility |
|---|---|
| `base.css` | Original theme, storefront additions, legacy manager layouts, migration helpers |
| `tokens.css` | 16 shared palette tokens (`--ss-ds-*`), using existing exact colors |
| `auth.css` | Authentication and existing auth foundation primitives |
| `manager-workspace.css` | Manager shell, tables, products, inventory, orders and delivery |
| `customer.css` | Storefront, catalog, cart and checkout |
| `account.css` | Addresses, customer orders and assistant |

Section comments support navigation and regression checks. Add new rules to the relevant existing stylesheet or a justified local module. The shared palette and role-specific accents should remain consistent. Bootstrap is served locally from `web/public/vendor/` with its license.

The following standards are proposed targets, not a claim of WCAG compliance.

## Product style direction

- **Manager:** restrained and compact; neutral grey application canvas, white work surfaces, subtle dividers, sidebar/navigation, readable status chips. Use a desktop two-column workspace only where it improves operations; forms are not squeezed beside large tables by default.
- **Customer:** warmer visual language with clear commerce hierarchyâ€”brand, navigation, product imagery, search, price, stock and action. Do not copy the dense management sidebar into the storefront.
- **Consistency:** same type family, token set, field states, icon weight, feedback semantics and accessibility standards across both experiences.

## Interface token guidance

| Token | Suggested initial value | Purpose |
|---|---|---|
| `--ss-bg` | `#F7F8FA` | Manager/background canvas |
| `--ss-surface` | `#FFFFFF` | Content cards, tables, dialogs |
| `--ss-text` | `#111827` | Main text |
| `--ss-text-muted` | `#667085` | Secondary text (verify contrast on usage) |
| `--ss-border` | `#E5E7EB` | Quiet boundaries |
| `--ss-primary` | `#2563EB` | Focused actions and active state |
| `--ss-success` | `#087F5B` | Success/status, with textual label |
| `--ss-warning` | `#B54708` | Warnings; contrast-check backgrounds |
| `--ss-danger` | `#B42318` | Destructive state, with confirm |
| `--ss-radius-sm/md/lg` | `6px / 10px / 14px` | Inputs, cards, dialogs |
| `--ss-space` | `4px` base scale | 4, 8, 12, 16, 24, 32 spacing |
| `--ss-focus` | high-contrast 2px ring | Visible keyboard focus |

Use a modern system sans-serif stack unless a tested installed font is selected. Default content 14â€“16px; dense table copy never below accessible readable size. Headings use a controlled hierarchy, not a heavy banner above every CRUD form. Prefer neutral shadows and 1px borders over large colorful gradients. Use simple consistent line icons; avoid emoji as the main functional icon system.

## Layout measures

- Manager desktop: sidebar approx. 224â€“256px expanded, ~64â€“72px compact; topbar ~56â€“64px. Responsive single-column/mobile drawer at smaller widths. Keep all shortcuts reachable by keyboard; preserve selected navigation state and permission gating.
- Manager content: flexible width for operations tables; use max-width only for long forms, authentication and reading panels. Tables fill available work area and may use controlled internal horizontal scroll on small screens.
- Customer: content max ~1200â€“1280px where appropriate; catalog grid responsive from 1 column on narrow phones to 3â€“4 on large desktops depending on product cards and real imagery.
- Dialog/drawer: readable form max-width and limited scrolling. Never place irreversible stock/COD actions offscreen on mobile. Escape, cancel, focus trap and focus return must work.
- Proposed verification widths: 360, 390, 768, 1024 and 1440px. Verify 200% text scaling and zoom independently.

## Common control behavior

**Buttons:** exactly one prominent primary action per local context; separate destructive and secondary actions; disabled state with reason where possible; spinner plus label during writes; minimum sensible touch targets. Avoid large full-width admin buttons except at phone widths when useful.

**Forms:** label every input, use real names/IDs in selectors instead of raw numeric keys, group dependent fields, make validation explicit, preserve values after server failure, use correct keyboard/input types, align hints and errors, and do not suppress backend rejection details.

**Tables:** a simple table should be achievable with a shared wrapper and a small column configuration; no heavy data-grid behavior for five-column CRUD lists. Filter/sort only with actual supported server parameters, pagination reflecting server totals, stable primary and secondary text, consistent status styling, and compact row actions. For mobile choose a deliberate card/stacked view or a clearly scrollable table region with accessible headings, not an accidentally clipped page.

**Cards:** utility card (metric), item card (product), detail section (form/receipt), alert card (priority) should be different variants but share consistent radius, padding and typography.

**Status semantics:** order/payment/stock/delivery statuses must be distinguishable in text and shape, not color alone. Confirm exact backend status enums per component and maintain one centralized display-label map for each domain. `Unavailable` must not be rendered as `0`.

**Feedback:** success only after server confirmation; API errors display a safe retry action; mutation failures do not fabricate success. Uncertain checkout/inventory outcomes are distinct from failures and preserve existing idempotency recovery.

**Media:** protect authenticated blob URLs and revoke after use; enforce backend file constraints, avoid image layout shift, show useful missing-photo fallback. No untrusted external media URLs or leaking private storage keys.

**Motion:** light hover transitions only; respect `prefers-reduced-motion`; avoid visual movement of buttons, intrusive blur and animation-heavy dashboards.

## CSS consolidation

S03 consolidates the stylesheet graph and shared palette while preserving former selector and declaration order (after expanding tokens and merged selector lists). No new framework or runtime dependency. Bootstrap, external fonts, breakpoints, specificity and legacy rules remain in place. R05 removes only audited legacy rules whose selectors all require a retired class absent from active source, plus exact redundant rules. Dynamic class families, mixed selectors and functional/attribute selectors are retained conservatively; live visual acceptance remains pending. Raw source CSS bytes increased modestly because explicit token references are longer than hex literals. This is a maintainability change, not a measured performance improvement. See [s03-validation.json (ZIP)][milestone-reports] for source comparison results.

## Data and dashboard integrity

The baseline dashboard exposes four totals via existing authenticated endpoints: products, categories, orders, and inventory alerts. Proposed recent orders / attention items must use actual accessible data. Revenue cards, trend charts, profit, conversion, notification counters and other analytics require real aggregation support and explicit authorization. Treat missing data as a feature dependency, not permission to invent numbers.

## Definition of a visually finished screen

A screen is complete only when its default, pending, zero-result, failed, forbidden and post-mutation states are coherent; it works on phone/tablet/desktop; focus/labels/contrast meet agreed accessibility requirements; and backend/security behavior is preserved. A screenshot alone never counts as functional acceptance. A source test alone never counts as browser acceptance.

## S04 shared controls

`components/shared/table-button.tsx` centralizes the native table action button variants (primary, secondary, ghost, danger). It defaults to `type="button"`; submit actions specify `type="submit"`. Navigation remains a link. Existing classes, labels, disabled states and event handlers remain intact. `forms.tsx` centralizes label, hint, error and ARIA wiring across text, select and textarea controls without changing their public interface or rendered wrapper. Transaction-specific forms still own validation and submit logic.

[milestone-reports]: history/2026-12-06-archive.zip
