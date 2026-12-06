# N09 live browser acceptance checklist — NOT YET RUN

Use disposable non-production API/PostgreSQL data and account setup; do not insert seed data into the user's actual database.

1. Run Next.js and FastAPI on the documented local origins; confirm `/api/v1/health/live` proxy, cookie Path, Secure and SameSite behavior, and successful Next.js build.
2. Visit `/manager` without a cookie: verify no dashboard/network-visible private content, then redirect to `/manager/login`.
3. Sign in as manager and super-admin separately; verify `/auth/me` role, `/auth/permissions`, permission-gated navigation and real four backend totals (including actual zero, errors as Unavailable).
4. Use customer, support, and inventory accounts at staff login/refresh; none may enter manager workspace. Confirm no protected API read is sent.
5. Temporarily revoke catalog/other permissions using a disposable test role/session; verify route navigation and direct URL attempts fail closed and API returns 403.
6. Let access token expire: verify at most one refresh per request and no network retry loops; remove the refresh cookie: login required.
7. Use separate browser profiles for customer and staff. Deliberately switch roles in the same disposable profile: confirm shared-cookie replacement is detected and no cross-role content appears.
8. Sign out and confirm server session revocation (including browser reload and back navigation). Test logout network loss and retry/status warning.
9. Compare manager login, header/navigation/dashboard against the original static manager UI on desktop and narrow/mobile viewport. Exercise keyboard focus, skip link, screen reader status and top-bar sign out.
10. Confirm no stored access/refresh tokens in Web Storage or IndexedDB, no Next SSR/cache output containing staff data, no fake metrics and no changes to old frontend/PHP/deployment.

All cases above require a running browser/API and remain **open**.
