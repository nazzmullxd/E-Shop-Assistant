# SmartStock interactive demo

Open `/demo` on the Vercel site. The demo runs independently of FastAPI, PostgreSQL, SMTP and
external AI providers. Sample data and changes stay in the browser tab's session storage. No
payment, parcel, email, real account or production record is created. Use fictional details only.

## Workspaces

Choose a role using **Explore as**. Roles are demonstration controls, not real sign-in credentials.
Each role has its own visible workspaces and action checks.

| Role            | Working demonstrations                                                                                                                                                                                                                                                        |
| --------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Customer        | Search/filter/sort products; inspect product details; whole and fractional quantities; cart; saved addresses; delivery quotes; simulated COD checkout; owned order tracking/cancellation; support requests; profile/email verification; sessions; help and shopping assistant |
| Administrator   | Overview; categories/products/prices/publication; stock receipts and batches; order fulfilment; delivery; public support replies/internal notes; help publication; simulated invitations/account activation; activity and staff assistant                                     |
| Store manager   | Store operations and assistance; staff-account administration remains restricted                                                                                                                                                                                              |
| Inventory staff | Stock and expiry inspection; sample receipts; catalog inspection; stock insights and assistant                                                                                                                                                                                |
| Support staff   | Request handling, internal notes, published guidance, and a support assistant restricted to tickets and help                                                                                                                                                                  |
| Delivery staff  | Ready orders, dispatch, sample delivery notes and completion; sample sessions                                                                                                                                                                                                 |

## Suggested walkthrough

1. As Customer, add rice and milk, adjust quantities, and place a demo order.
2. Switch to Administrator, open **Order fulfilment**, confirm the order, start packing, and mark it
   ready for dispatch.
3. Switch to Delivery staff, dispatch that order and mark it delivered with a sample note.
4. Switch back to Customer and view the updated history in **My orders**.
5. Open a customer support request. As Support staff, add an internal note and a public reply.
   Return to Customer to verify that only the public reply appears.
6. As Inventory staff, receive milk, then ask the staff assistant what needs reordering.
7. As Administrator, create a product, receive stock, publish help guidance and simulate a staff
   invitation. Check the corresponding customer views.

Orders reserve eligible stock from the earliest-expiring batch first. Expired batches cannot be
sold. Cancelling a pending or confirmed order restores its reservations once. Prices are stored in
paisa; stock uses thousandths of a unit. The sample business date is shown in staff views and does
not represent a live warehouse clock.

## Assistant behaviour

Replies are explicitly labeled **simulated**. A deterministic demo engine reads current sample
catalog, order, inventory, support and published-help records. It can recommend products within a
budget, track the sample customer's orders, summarize reorder needs, and link to source workspaces.
It refuses unsupported access and autonomous commerce writes. Publishing guidance or changing stock
updates subsequent answers.

The production backend's provider-backed AI is a separate integration. The demo does not claim to
call an LLM or send messages to customers. Email verification, password recovery and staff
invitation acceptance are also labeled simulations.

## Isolation and reset

Only `smartstock.demo.v1` in session storage is used. A versioned, bounded event history replays
validated actions after reload. A separate browser context starts fresh. Malformed or incompatible
data falls back to the seed scenario. **Reset demo** clears demo changes and conversations without
touching real application credentials or other storage keys. If session storage is blocked, the
current page still works and explains that changes will be lost on reload. A session supports up to
500 actions before reset.

This is a single-tab demonstration. It does not demonstrate concurrent database transactions, actual
identity verification, real provider generation, outbound email, file uploads or scheduled backend
workers. Those require the real services and their separate acceptance checks. PostgreSQL
provisioning remains deferred.

## Verification

`web/tests/demo.test.mjs` verifies financial totals, FEFO allocation, expired stock, overselling,
cancellation, role checks, grounded replies and event replay. `scripts/acceptance/browser_demo.py`
exercises connected customer/staff journeys, mobile layout, isolation and reset without API
fixtures. It blocks the production API namespace and fails if the demo attempts to use it. CI runs
these browser journeys against both hosted frontend profiles.
