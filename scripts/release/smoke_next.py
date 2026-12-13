#!/usr/bin/env python3
"""Read-only gateway smoke: verify a running candidate gateway without user/test data.

No credentials, records, or mutations. This is NOT browser or financial-flow acceptance.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class BlockRedirects(HTTPRedirectHandler):
    """Treat a redirect as an observed response, never follow to an unknown target."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


NO_REDIRECT_OPENER = build_opener(BlockRedirects())


def verification_redirect_ok(status: int, headers: dict[str, str], base: str) -> bool:
    """Allow relative or absolute redirect only when its origin and target match exactly."""
    location = next((value for key, value in headers.items() if key.lower() == "location"), "")
    if status != 302 or not location or location.startswith("//"):
        return False
    origin = urlsplit(base)
    target = urlsplit(urljoin(base.rstrip("/") + "/", location))
    return (
        (target.scheme.lower(), target.netloc.lower())
        == (origin.scheme.lower(), origin.netloc.lower())
        and target.username is None
        and target.password is None
        and target.path == "/verify-email"
        and target.query == "token=read-only"
        and not target.fragment
    )


def get(base: str, path: str) -> tuple[int, str, dict[str, str]]:
    url = urljoin(base.rstrip("/") + "/", path.lstrip("/"))
    req = Request(
        url, headers={"Accept": "text/html, application/json, */*", "Cache-Control": "no-store"}
    )
    try:
        with NO_REDIRECT_OPENER.open(req, timeout=8) as response:
            return (
                response.status,
                response.read(300_000).decode("utf-8", "replace"),
                dict(response.headers.items()),
            )
    except HTTPError as error:
        return (
            error.code,
            error.read(100_000).decode("utf-8", "replace"),
            dict(error.headers.items()),
        )


def check(base: str) -> list[dict]:
    checks = [
        ("customer home", "/", (200,), ("<html",)),
        ("catalog", "/products", (200,), ("<html",)),
        ("customer login", "/login", (200,), ("<html",)),
        ("customer registration", "/register", (200,), ("<html",)),
        ("email verification", "/verify-email", (200,), ("<html",)),
        ("cart route", "/cart", (200,), ("<html",)),
        ("addresses route", "/addresses", (200,), ("<html",)),
        ("checkout route", "/checkout", (200,), ("<html",)),
        ("orders route", "/orders", (200,), ("<html",)),
        ("assistant route", "/assistant", (200,), ("<html",)),
        ("manager login", "/manager/login", (200,), ("<html",)),
        ("manager dashboard route", "/manager", (200,), ("<html",)),
        ("manager categories", "/manager/categories", (200,), ("<html",)),
        ("manager products", "/manager/products", (200,), ("<html",)),
        ("manager inventory", "/manager/inventory", (200,), ("<html",)),
        ("manager orders", "/manager/orders", (200,), ("<html",)),
        ("manager delivery", "/manager/delivery", (200,), ("<html",)),
        ("API liveness", "/api/v1/health/live", (200,), ('"ok"',)),
        ("PostgreSQL readiness", "/api/v1/health/ready", (200,), ('"ok"',)),
        ("customer data anonymous access denied", "/api/v1/customers/me/orders", (401, 403), ()),
        ("manager data anonymous access denied", "/api/v1/admin/orders", (401, 403), ()),
        ("legacy customer link bridge", "/index.html", (200,), ("legacy-route-bridge.mjs",)),
        ("legacy manager link bridge", "/manager.html", (200,), ("legacy-route-bridge.mjs",)),
        ("legacy bridge script", "/legacy-route-bridge.mjs", (200,), ("legacyRouteDestination",)),
        (
            "verification URL redirect",
            "/verify-email/index.html?token=read-only",
            (302, 307, 308),
            (),
        ),
    ]
    results: list[dict] = []
    for label, path, expected_codes, substrings in checks:
        try:
            status, body, headers = get(base, path)
            ok = status in expected_codes and all(v.lower() in body.lower() for v in substrings)
            if path.startswith("/api/v1/"):
                ok = ok and "nosniff" in headers.get("X-Content-Type-Options", "").lower()
            if path == "/legacy-route-bridge.mjs":
                ok = ok and "javascript" in headers.get("Content-Type", "").lower()
            if path == "/verify-email/index.html?token=read-only":
                # Require the actual same-origin redirect, not an automatically followed 200
                # from a different domain or path.
                ok = verification_redirect_ok(status, headers, base)
            results.append({"check": label, "path": path, "pass": bool(ok), "status": status})
        except (OSError, ValueError, URLError) as error:
            results.append(
                {"check": label, "path": path, "pass": False, "error_type": type(error).__name__}
            )

    # Verify that Next.js assets actually serve via the gateway, not only HTML shells.
    try:
        status, body, _ = get(base, "/")
        match = re.search(r"/(?:_next/static)/[A-Za-z0-9_./-]+\.js", body)
        if not match:
            results.append(
                {
                    "check": "Next.js chunk referenced by HTML",
                    "pass": False,
                    "error": "no chunk found",
                }
            )
        else:
            chunk_status, _, headers = get(base, match.group(0))
            results.append(
                {
                    "check": "Next.js chunk fetched",
                    "pass": chunk_status == 200
                    and "javascript" in headers.get("Content-Type", "").lower(),
                    "status": chunk_status,
                }
            )
    except (OSError, ValueError, URLError) as error:
        results.append(
            {"check": "Next.js chunk fetched", "pass": False, "error_type": type(error).__name__}
        )
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument("--json-output", help="Write non-sensitive evidence to this path")
    args = parser.parse_args()
    parts = urlsplit(args.base_url)
    if (
        parts.scheme not in {"http", "https"}
        or not parts.netloc
        or parts.username
        or parts.password
        or parts.path not in {"", "/"}
        or parts.query
        or parts.fragment
    ):
        parser.error(
            "base URL must contain only HTTP(S) scheme and host[:port], without credentials"
        )
    results = check(args.base_url)
    report = {
        "base_url": args.base_url,
        "checks": results,
        "passed": sum(r["pass"] for r in results),
    }
    report["failed"] = len(results) - report["passed"]
    print(json.dumps(report, indent=2))
    if args.json_output:
        from pathlib import Path

        Path(args.json_output).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 1 if report["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
