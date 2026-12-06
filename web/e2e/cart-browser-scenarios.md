# N05 browser acceptance cases (not executed in this sandbox)

Environment: network-enabled Next.js + FastAPI + PostgreSQL, with disposable verified customer and owned test products/variants created **manually in a non-production environment**. Do not seed the deployed database. Observe network calls in browser devtools; ensure auth uses same-origin `/api/v1` and HttpOnly refresh cookies. Record desktop and mobile screenshots beside the unchanged static storefront.

1. Guest navigates to `/cart`: verify guard redirects to `/login?next=%2Fcart`; logging in returns to `/cart`. Staff identity must be denied access.
2. With an empty cart, refresh and sign out/sign in again: page shows an empty state, and GET quote returns `empty_cart` blocker. No checkout link is enabled.
3. Add a published in-stock variant from product detail; navigate to `/cart`, reload browser and restore via refresh cookie. Confirm the same server cart and BDT totals, no client storage bearer token and no seed data.
4. Whole-quantity variant: update to an integer, confirm absolute PUT only and new quote. Enter `1.5` for a whole-only item: backend 409 must be shown, and a fresh quote must be fetched. Cart read contract omits the variant's fractional flag, so frontend cannot infer it reliably.
5. Fractional variant: update to `1.250`; verify the API receives an exact decimal string, response retains requested precision and displayed total comes from quoted server price. Reject zero, negative, exponent and more than three decimal places without sending a PUT.
6. Reduce available stock in a concurrent authorized manager test session; refresh cart. Confirm insufficiency/out-of-stock blocker, disabled checkout and ability to reduce/remove affected line. Changes during a write must surface backend quote results.
7. Remove one line, clear remaining cart with confirmation, retry read/quote, and verify account isolation from a second test customer.
8. Attempt rapid double-click Update/Remove/Clear and add-to-cart from two product tiles within the **same tab**; only one pending action per cart panel, and add button writes are sequenced. Test two separate tabs independently: cross-tab lost updates are a documented unresolved backend-API limitation.
9. Simulate API 503 or lost connectivity for quote and for PUT, including after a server-accepted PUT when quote refresh fails. Show explicit retry, no fabricated prices, no checkout action until an authoritative quote is recovered.
10. Verify `priced_at` label, delivery fee disclaimer, order summary, screen-reader labels and keyboard navigation. Check narrow mobile viewport cart grid against the existing SmartStock theme.
11. `/checkout` remains N06 preview: do **not** place production orders in N05 or claim end-to-end COD parity.

Only mark Milestone B3 accepted after real Next.js installation/build, live API/database interaction and these browser/visual cases have been executed and documented. Preserve the previous MVP deployment until N14.
