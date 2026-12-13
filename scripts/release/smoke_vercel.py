#!/usr/bin/env python3
"""Read-only frontend hosting smoke. Protected previews use the authenticated Vercel CLI.

Reports configuration/transport evidence only. No orders, accounts, mail or AI calls.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from smoke_next import get, verification_redirect_ok


def cli_get(base: str, path: str, cli: str) -> tuple[int, str, dict]:
    with tempfile.TemporaryDirectory(prefix="smartstock-vercel-smoke-") as directory:
        headers = Path(directory) / "headers"
        body = Path(directory) / "body"
        result = subprocess.run(
            [
                cli,
                "curl",
                base + path,
                "--",
                "--silent",
                "--show-error",
                "--max-time",
                "25",
                "--dump-header",
                str(headers),
                "--output",
                str(body),
            ],
            capture_output=True,
            timeout=40,
            check=False,
        )
        if result.returncode or not headers.exists() or not body.exists():
            raise RuntimeError(
                "Authenticated Vercel request failed; inspect CLI connection and project"
            )
        blocks = re.split(r"\r?\n\r?\n", headers.read_text(encoding="utf-8"))
        block = next((part for part in reversed(blocks) if part.startswith("HTTP/")), "")
        lines = block.splitlines()
        if not lines:
            raise RuntimeError("Missing HTTP status")
        status = int(lines[0].split()[1])
        values = {}
        for line in lines[1:]:
            if ":" in line:
                key, value = line.split(":", 1)
                values[key.lower()] = value.strip()
        return status, body.read_bytes()[:300_000].decode("utf-8", "replace"), values


def check(base: str, fetch, *, backend_unavailable: bool = False) -> list[dict]:
    results = []

    def observe(label, path, validate):
        try:
            status, body, headers = fetch(base, path)
            headers = {key.lower(): value for key, value in headers.items()}
            ok = bool(validate(status, body, headers))
            results.append({"check": label, "path": path, "status": status, "pass": ok})
            return status, body, headers
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
            results.append(
                {"check": label, "path": path, "pass": False, "error_type": type(error).__name__}
            )
            return 0, "", {}

    def html(status, body, headers):
        return (
            status == 200
            and "<html" in body.lower()
            and headers.get("x-content-type-options") == "nosniff"
            and headers.get("x-frame-options") == "DENY"
        )

    _, home, _ = observe("storefront HTML and security headers", "/", html)
    for path in ["/login", "/register", "/products", "/manager/login", "/assistant"]:
        observe("page and security headers", path, html)
    for path in [
        "/verify-email",
        "/reset-password",
        "/accept-staff-invitation",
        "/account/verify-email-change",
    ]:
        observe(
            "email token privacy",
            path,
            lambda status, body, h: (
                html(status, body, h) and h.get("referrer-policy") == "no-referrer"
            ),
        )
    for path in ["/index.html", "/manager.html"]:
        observe(
            "bookmark bridge",
            path,
            lambda s, b, h: (
                s == 200
                and "legacy-route-bridge.mjs" in b
                and h.get("referrer-policy") == "no-referrer"
                and "no-store" in h.get("cache-control", "")
            ),
        )
    observe(
        "bookmark JavaScript MIME",
        "/legacy-route-bridge.mjs",
        lambda s, b, h: (
            s == 200 and "javascript" in h.get("content-type", "") and "legacyRouteDestination" in b
        ),
    )
    observe(
        "verification redirect and query",
        "/verify-email/index.html?token=read-only",
        lambda s, b, h: (
            verification_redirect_ok(s, {"Location": h.get("location", "")}, base)
            and h.get("referrer-policy") == "no-referrer"
        ),
    )
    observe(
        "local Bootstrap asset",
        "/vendor/bootstrap-5.3.3.min.css",
        lambda s, b, h: s == 200 and "text/css" in h.get("content-type", "") and "Bootstrap" in b,
    )
    match = re.search(r"/_next/static/[A-Za-z0-9_./-]+\.js", home)
    if match:
        observe(
            "Next.js client chunk",
            match.group(0),
            lambda s, b, h: s == 200 and "javascript" in h.get("content-type", ""),
        )
    else:
        results.append({"check": "Next.js client chunk", "pass": False})
    if backend_unavailable:
        for path in [
            "/api/v1/health/live",
            "/api/v1/health/ready",
            "/api/v1/auth/session",
            "/media/not-connected.png",
        ]:
            observe(
                "explicit unavailable service",
                path,
                lambda s, b, h: (
                    s == 503
                    and '"SERVICE_UNAVAILABLE"' in b
                    and "no-store" in h.get("cache-control", "")
                ),
            )
    else:
        for path in ["/api/v1/health/live", "/api/v1/health/ready"]:
            observe(
                "backend health",
                path,
                lambda s, b, h: (
                    s == 200 and '"ok"' in b and "no-store" in h.get("cache-control", "")
                ),
            )
        for path in ["/api/v1/customers/me/orders", "/api/v1/admin/orders"]:
            observe(
                "anonymous record access denied",
                path,
                lambda s, b, h: s in {401, 403} and "no-store" in h.get("cache-control", ""),
            )
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument(
        "--vercel-cli", help="Authenticated vercel executable for protected previews"
    )
    parser.add_argument("--expect-backend-unavailable", action="store_true")
    parser.add_argument("--json-output", type=Path)
    args = parser.parse_args()
    try:
        url = urlsplit(args.base_url)
        valid = url.scheme == "https" or (
            url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1"}
        )
        valid = (
            valid
            and bool(url.hostname)
            and not url.username
            and not url.password
            and not url.path
            and not url.query
            and not url.fragment
        )
        _ = url.port
    except ValueError:
        valid = False
    if not valid:
        parser.error(
            "base URL must be an HTTPS origin, or an HTTP loopback origin for local checks"
        )
    fetch = (lambda base, path: cli_get(base, path, args.vercel_cli)) if args.vercel_cli else get
    results = check(args.base_url, fetch, backend_unavailable=args.expect_backend_unavailable)
    report = {
        "scope": "backend-free preview"
        if args.expect_backend_unavailable
        else "frontend and API transport",
        "checks": results,
        "passed": sum(item["pass"] for item in results),
        "failed": sum(not item["pass"] for item in results),
        "release_ready": False,
        "database_workflows": "not exercised",
    }
    encoded = json.dumps(report, indent=2) + "\n"
    print(encoded, end="")
    if args.json_output:
        args.json_output.write_text(encoded, encoding="utf-8")
    return 1 if report["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
