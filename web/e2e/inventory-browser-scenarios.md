# N12 manual browser + live PostgreSQL acceptance checklist (not executed)

Use a disposable migrated PostgreSQL instance and intentionally created disposable stock records; never production or automatic seed records. Run a real Next.js dev/production server with FastAPI on the same origin proxy. Confirm all actions against persisted backend ledger and availability, not screenshots alone.

- [ ] Manager signs in and opens `/manager/inventory?variant_id=<test_variant>`; invalid/missing variant returns correct error/empty state; no stale stock from another variant appears.
- [ ] Read-only manager sees availability/batches/alerts; mutation forms are hidden. Independently withhold `inventory.ledger.read` and confirm movement/reconciliation views are hidden and backend returns 403. Verify roles and permission revocation.
- [ ] Load multiple pages of batches, alerts, movements and reconciliation; verify filters (status, expiry, alert horizon/kind, variant, movement kind) match backend rows and totals.
- [ ] Receive available stock with expiry and optional lot code; verify exact batch, ledger receipt, alerts and availability; quarantine lot separately; check duplicate lot, expired lot and expiry-required rejection.
- [ ] Attempt fractional receipt to whole-unit variant (422) and valid fractional receipt to fractional variant; check exact decimal preservation.
- [ ] Adjust stock up and down, damage and expiry write-off; reject adjustment exceeding unreserved balance, invalid reason and blocked/reserved inventory.
- [ ] Transition available -> quarantined, then other permitted transitions; reject invalid transition, expired-to-available, closing nonzero stock or reserved batch. On failed PATCH, refresh authoritative batch status before retrying.
- [ ] Simulate network disconnect *after* backend commit for receipt/adjustment. Reload same tab, verify the pending key and payload survive; explicit retry returns replay without another movement. Confirm identical key/different payload is a 409 conflict, not a new write. Reconcile before discard.
- [ ] Verify stock changes affect public availability/FEFO and checkout only when backend says so, including concurrent reservations and order-related changes.
- [ ] Verify no access/refresh credentials in sessionStorage, localStorage, URL or rendered HTML. All staff data requests are no-store and authenticated.
- [ ] Compare original SmartStock manager inventory visual layout on desktop/mobile; verify keyboard focus, validation/error states, loading, pagination and all action confirmations.
- [ ] Run lint, semantic typecheck, Next build, browser tests and Docker startup when dependencies can be installed. Document pass/fail and only then consider Milestone C4 acceptance.
