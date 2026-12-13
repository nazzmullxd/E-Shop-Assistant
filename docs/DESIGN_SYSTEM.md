# Interface styling

Six stylesheets are imported in order by `web/src/app/layout.tsx`:

| File                    | Responsibility                                               |
| ----------------------- | ------------------------------------------------------------ |
| `base.css`              | Shared theme, storefront shell and foundational layouts      |
| `tokens.css`            | The existing `--ss-ds-*` shared palette                      |
| `auth.css`              | Sign-in, verification, recovery and invitation forms         |
| `manager-workspace.css` | Staff shell, tables, catalog, inventory, orders and delivery |
| `customer.css`          | Storefront, catalog, cart and checkout                       |
| `account.css`           | Account, addresses, customer orders, support and assistants  |

The independent demo owns `features/demo/demo.css`. Bootstrap is served locally from
`web/public/vendor/` with its license. Add rules to the responsible existing file; preserve import
order and specificity. Do not introduce another style framework or maintain historical section
boundaries and stylesheet hashes.

## Shared controls

`components/shared/forms.tsx` provides labels, hints, errors and ARIA wiring for
text/select/textarea fields. `table-button.tsx` provides native table-action variants; submit
buttons explicitly set `type="submit"`. Navigation remains a link. `focused-dialog.tsx` manages
keyboard containment, Escape/cancel and focus return. Transaction-specific components retain their
own validation and submit behavior.

Customer pages use a warmer commerce layout; staff pages use a compact operational layout with
role-specific navigation. Preserve the current palette, field states, status labels, responsive
breakpoints and reduced-motion rules. Use text as well as color to distinguish order, payment, stock
and delivery status.

## Behavior and verification

Show success only after a validated server response. An uncertain mutation keeps its
retry/reconciliation state. Loading, empty, failed and forbidden states need useful feedback; an
unavailable dashboard total must not display as zero. Dashboard cards use existing authorized
product/category/order/inventory totals.

Tables use server-supported filtering/pagination and a deliberate mobile layout. Forms retain
entered values after errors. Authenticated image previews use Blob URLs and revoke them after use;
private storage keys and untrusted remote image URLs must not leak into the UI.

Verify phone/tablet/desktop widths, overflow, keyboard navigation, modal focus, labels,
announcements, contrast, 200% zoom and reduced motion. Source checks and screenshots are targeted
evidence, not a claim of full accessibility compliance.
