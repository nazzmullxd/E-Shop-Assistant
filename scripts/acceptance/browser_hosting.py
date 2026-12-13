"""Browser and HTTP checks for native Next.js hosting without the Nginx gateway.

Uses an isolated unavailable backend in preview mode, never synthetic business records.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from contextlib import nullcontext
from pathlib import Path
from urllib.parse import urlsplit

from browser_account_flows import standalone_server
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "release"))
from smoke_next import get
from smoke_vercel import check


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:3000")
    parser.add_argument("--start-server", action="store_true")
    parser.add_argument("--preview-only", action="store_true")
    parser.add_argument("--frontend-only", action="store_true")
    parser.add_argument(
        "--protected", action="store_true", help="Use VERCEL_OIDC_TOKEN from vercel env run"
    )
    args = parser.parse_args()
    base = args.base_url
    url = urlsplit(base)
    if url.path or url.query or url.fragment or url.username or url.password:
        parser.error("base URL must contain only scheme and host[:port]")
    if args.start_server and (
        url.scheme != "http" or url.hostname not in {"127.0.0.1", "localhost"}
    ):
        parser.error("local server startup requires an HTTP loopback origin")
    if not args.start_server and url.scheme != "https":
        parser.error("remote verification requires HTTPS")
    token = os.environ.get("VERCEL_OIDC_TOKEN") if args.protected else None
    if args.protected and not token:
        parser.error("Run this command through vercel env run; do not paste or log tokens")
    errors = []
    completed = []
    with standalone_server(base) if args.start_server else nullcontext():
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                channel="msedge" if os.name == "nt" else None, headless=True
            )
            context = browser.new_context(viewport={"width": 390, "height": 844})
            if token:
                # Attach the credential only to this deployment, never fonts or external links.
                def authenticated(route):
                    headers = dict(route.request.headers)
                    if urlsplit(route.request.url).netloc == url.netloc:
                        headers["x-vercel-trusted-oidc-idp-token"] = token
                    route.continue_(headers=headers)

                context.route("**/*", authenticated)
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(type(error).__name__))
            page.goto(base + "/login")
            if args.preview_only or args.frontend_only:
                notice = "SmartStock preview" if args.preview_only else "SmartStock service setup"
                expect(page.get_by_role("status").filter(has_text=notice)).to_be_visible()
                # Use the browser's real same-origin transport; no API interception.
                result = page.evaluate("""async () => {
                  const r = await fetch('/api/v1/health/ready');
                  return {
                    status:r.status, body:await r.json(), cache:r.headers.get('cache-control')
                  };
                }""")
                assert (
                    result["status"] == 503
                    and result["body"]["error"]["code"] == "SERVICE_UNAVAILABLE"
                )
                assert "no-store" in result["cache"]
                completed.append("service notice and real unavailable API response")
            for old, new in [
                ("/index.html#/products?q=rice", "/products?q=rice"),
                ("/index.html#//outside.example.com", "/"),
                ("/index.html#/products?evil=1&q=rice", "/products?q=rice"),
                ("/manager.html#/login", "/manager"),
            ]:
                page.goto(base + old)
                # Anonymous manager redirects to its own login after the bridge.
                if new == "/manager":
                    expect(page).to_have_url(
                        re.compile(re.escape(base) + r"/manager(?:/login.*)?$")
                    )
                else:
                    expect(page).to_have_url(base + new)
            completed.append(
                "bookmark hash routing, query allowlist and external redirect rejection"
            )
            page.goto(base + "/reset-password?token=" + "T" * 64)
            expect(page).to_have_url(base + "/reset-password")
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            completed.append("email token scrubbing and mobile layout")
            browser.close()
        if (args.preview_only or args.frontend_only) and not args.protected:
            results = check(base, get, backend_unavailable=True)
            assert all(row["pass"] for row in results), [row for row in results if not row["pass"]]
            completed.append(f"{len(results)} native HTTP asset, privacy and unavailability checks")
    assert not errors, errors
    print(
        json.dumps(
            {
                "scope": "native frontend hosting",
                "checks": completed,
                "browser_errors": errors,
                "database_workflows": "not exercised",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
