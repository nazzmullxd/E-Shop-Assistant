# N07 — Customer order history, tracking and cancellation: browser acceptance checklist

Use a disposable PostgreSQL instance with a genuine customer, a second genuine customer, and orders created through the backend checkout flow; do not insert demo users/orders into any deployed database. Prefer isolated transactions or scripted rollback. These are **manual acceptance scenarios**, not a claim that browser E2E was performed.

1. Authenticate as Customer A; visit `/orders` via the navbar and the checkout receipt; assert paginated, most-recent-first orders and exact backend totals. Test no orders, empty beyond-last page, previous/next and navigation refresh.
2. Submit COD checkout with an owned saved address; follow receipt to `/orders/{order_id}` and verify order number, item/variant/quantity/unit/snapshot prices, discounts, COD payment and snapshotted delivery fee/address match the persisted FastAPI order.
3. On order detail refresh, verify `/tracking` status events are loaded, including notes and timestamps, without synthesizing milestones. Confirm initial pending, manager confirmed/processing/packed/out_for_delivery/delivered transitions as allowed, then refresh page and compare backend status.
4. Cancel a pending order: confirmation dialog **Cancel** must make no network mutation; confirmation dialog **OK** sends one authenticated POST to `/customers/me/orders/{id}/cancel`. Only show success after a confirmed `status=cancelled` response; observe the resulting cancellation timeline and absence of the cancel control.
5. Attempt cancellation after manager confirmation; server must reject. UI must display an error and never pretend the order changed to cancelled. Reload should show latest server status. Confirm backend reservation release only for successfully cancelled pending orders.
6. While authenticated as Customer B, manually enter Customer A's `/orders/{id}`; require indistinguishable 404/403 generic UI and no order details. Test missing, malformed (`abc`, `-1`, `0`, too-large integer) and deleted orders similarly. Verify the tracking/cancel endpoints also enforce ownership.
7. Sign out while viewing an owned order, sign in as another customer and revisit; ensure no previous user's details or tracking are retained in the UI. Test expired refresh token and API downtime states.
8. Simulate tracking endpoint failure after successful detail load; warn and label saved detail status history as fallback. Simulate stale tracking/order reads during manager status changes, and ensure UI flags disagreement rather than making up a transition.
9. On narrow mobile layout, verify preserved SmartStock cards, responsive two-column layout, timeline visibility, keyboard confirmation focus, pagination, and browser back/forward behavior.
10. Verify all customer GET/POST responses carry `Cache-Control: private, no-store`; session access token remains memory-only. No identity, prices or status are supplied in cancel POST body.

N01–N07 remain source-level deliveries until `npm install`, `npm run lint`, `npm run typecheck`, `npm run build`, actual customer/backend/PostgreSQL integrations and visual browser checks pass.
