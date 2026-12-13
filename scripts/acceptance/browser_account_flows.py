"""Production Next.js browser checks with isolated, in-browser API fixtures.

No application records are created. These checks exercise UI behavior, not live
PostgreSQL, SMTP, or AI-provider integration. Requires Python Playwright and Edge
on Windows, or an installed Playwright Chromium on other platforms.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager, nullcontext
from copy import deepcopy
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

STAMP = "2026-12-06T10:00:00Z"
TOKEN = "T" * 64


@contextmanager
def standalone_server(origin):
    """Start only the built frontend, without FastAPI or database processes."""
    web = Path(__file__).resolve().parents[2] / "web"
    server = web / ".next/standalone/server.js"
    node = shutil.which("node")
    if not node or not server.is_file():
        raise RuntimeError("Install Node and build web/ before starting browser acceptance.")
    for name in ["public", ".next/static"]:
        shutil.copytree(web / name, web / ".next/standalone" / name, dirs_exist_ok=True)
    target = urlsplit(origin)
    try:
        connection = socket.create_connection((target.hostname, target.port or 80), timeout=0.5)
    except OSError:
        pass
    else:
        connection.close()
        raise RuntimeError("The requested port is in use. Choose a free loopback port.")
    env = {
        **os.environ,
        "HOSTNAME": target.hostname,
        "PORT": str(target.port or 80),
        "NEXT_TELEMETRY_DISABLED": "1",
    }
    with tempfile.TemporaryFile() as log:
        process = subprocess.Popen(
            [node, str(server)],
            cwd=web,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        try:
            for _ in range(120):
                if process.poll() is not None:
                    raise RuntimeError(
                        "The standalone frontend could not start. Use a free loopback port."
                    )
                try:
                    with urlopen(origin + "/manager/login", timeout=1) as response:
                        if response.status == 200:
                            break
                except (OSError, URLError):
                    pass
                time.sleep(0.25)
            else:
                raise RuntimeError("The standalone frontend did not become ready.")
            yield
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)


def paged(items, size=20):
    return {
        "data": {
            "items": items,
            "pagination": {
                "page": 1,
                "page_size": size,
                "total_items": len(items),
                "total_pages": 1 if items else 0,
                "has_next": False,
                "has_previous": False,
            },
        }
    }


class Fixture:
    def __init__(self, context, role, *, authenticated=True):
        self.authenticated = authenticated
        self.calls = []
        self.bad_profile = False
        self.foreign_profile = False
        self.role = role
        self.user = {
            "id": 11 if role == "customer" else 44,
            "full_name": "Browser Account",
            "email": "account@example.com",
            "role": role,
        }
        self.profile = {
            "id": self.user["id"],
            "full_name": self.user["full_name"],
            "email": self.user["email"],
            "phone": None,
            "email_verified_at": STAMP,
            "phone_verified_at": None,
            "created_at": STAMP,
            "updated_at": STAMP,
        }
        self.members = [
            {
                "id": 44,
                "full_name": "Browser Administrator",
                "username": "administrator",
                "email": "admin@example.com",
                "phone": None,
                "role": "super_admin",
                "is_active": True,
                "email_verified_at": STAMP,
                "created_at": STAMP,
                "updated_at": STAMP,
            }
        ]
        self.sessions = [
            {
                "id": number,
                "created_at": STAMP,
                "last_used_at": STAMP,
                "expires_at": "2027-01-01T00:00:00Z",
                "revoked_at": None,
                "status": "active",
                "is_current": number == 1,
                "browser": "Edge" if number == 1 else "Firefox",
                "platform": "Windows",
                "device_type": "desktop",
                "ip_address_masked": "127.0.x.x",
            }
            for number in [1, 2]
        ]
        context.route("**/api/v1/**", self.handle)
        # Local CSS and system-font fallbacks must work when remote font services fail.
        context.route("https://fonts.googleapis.com/**", lambda route: route.abort())
        context.route("https://fonts.gstatic.com/**", lambda route: route.abort())

    def permissions(self):
        rights = ["catalog.products.read"]
        if self.role == "super_admin":
            rights += [
                "team.manage",
                "auth_audit.read",
                "assistant.manager.use",
                "assistant.support.use",
                "support.tickets.read",
            ]
        elif self.role == "support":
            rights += ["support.tickets.read", "assistant.support.use"]
        elif self.role == "inventory":
            rights += ["inventory.read"]
        return rights

    def handle(self, route):
        request = route.request
        path = urlsplit(request.url).path.removeprefix("/api/v1")
        method = request.method
        payload = request.post_data_json if request.post_data else None
        self.calls.append((method, path, deepcopy(payload)))
        data = None
        if path in {"/auth/refresh", "/auth/me", "/auth/permissions"} and not self.authenticated:
            route.fulfill(
                status=401,
                json={"error": {"code": "AUTH_REQUIRED", "message": "Sign in required."}},
            )
            return
        if path == "/auth/refresh":
            data = {"data": {"user": self.user, "access_token": "browser-fixture-token"}}
        elif path == "/auth/me":
            data = {"data": self.user}
        elif path == "/auth/permissions":
            data = {"data": {"role": self.role, "permissions": self.permissions()}}
        elif path == "/auth/logout":
            self.authenticated = False
            data = {"data": {"message": "Signed out."}}
        elif path == "/customers/me":
            if method == "PATCH":
                assert set(payload) == {"full_name", "phone"}
                self.profile.update(payload)
                self.user["full_name"] = payload["full_name"]
                if self.bad_profile:
                    self.bad_profile = False
                    route.fulfill(status=200, json={"data": {}})
                    return
            data = {"data": {**self.profile, **({"id": 999} if self.foreign_profile else {})}}
        elif path == "/customers/me/email-change":
            assert payload == {
                "new_email": "new@example.com",
                "current_password": "Current account password!",
            }
            data = {
                "data": {"message": "If the address is eligible, a verification link will be sent."}
            }
        elif path == "/customers/me/email-change/verify":
            assert payload == {"token": TOKEN}
            self.profile["email"] = self.user["email"] = "new@example.com"
            data = {
                "data": {
                    "message": "Your email address has been changed and verified.",
                    "profile": self.profile,
                }
            }
        elif path == "/auth/sessions":
            data = paged(self.sessions)
        elif path == "/auth/sessions/revoke-others":
            for row in self.sessions:
                if not row["is_current"]:
                    row.update(status="revoked", revoked_at=STAMP)
            data = {
                "data": {"message": "Other active sessions have been revoked.", "revoked_count": 1}
            }
        elif path.startswith("/auth/sessions/") and method == "DELETE":
            row = next(row for row in self.sessions if row["id"] == int(path.rsplit("/", 1)[1]))
            row.update(status="revoked", revoked_at=STAMP)
            route.fulfill(status=204)
            return
        elif path == "/admin/staff":
            if method == "POST":
                assert set(payload) == {"full_name", "username", "email", "phone", "role"}
                self.members.append(
                    {
                        **payload,
                        "id": 55,
                        "is_active": False,
                        "email_verified_at": None,
                        "created_at": STAMP,
                        "updated_at": STAMP,
                    }
                )
                data = {
                    "data": {"staff": self.members[-1], "message": "An invitation has been queued."}
                }
            else:
                data = paged(self.members)
        elif path.startswith("/admin/staff/55/"):
            member = self.members[-1]
            if path.endswith("/role"):
                member["role"] = payload["role"]
            elif path.endswith("/status"):
                member["is_active"] = payload["is_active"]
            data = {"data": {"staff": member, "message": "Staff change confirmed."}}
        elif path == "/admin/auth-events":
            data = paged(
                [
                    {
                        "id": 1,
                        "actor_user_id": 44,
                        "action": "auth.login.failed",
                        "session_id": None,
                        "ip_address_masked": "127.0.x.x",
                        "metadata": {"reason": "invalid_credentials"},
                        "created_at": STAMP,
                    }
                ],
                25,
            )
        elif path == "/admin/assistant/support-message":
            data = {
                "answer": "Found 1 open request. Review its source record.",
                "response_mode": "grounded_fallback",
                "provider_status": "unconfigured",
                "tools_used": ["support_queue"],
                "total_records": 1,
                "records": [
                    {
                        "title": "Delivery question",
                        "detail": "SS-7 · open",
                        "href": "/manager/support?ticket_id=7",
                    }
                ],
            }
        elif path == "/auth/staff/invitation/accept":
            assert payload == {
                "token": TOKEN,
                "new_password": "A strong invited password 123!",
                "confirm_password": "A strong invited password 123!",
            }
            data = {"data": {"message": "Staff invitation accepted. Sign in to your workspace."}}
        else:
            route.fulfill(
                status=404,
                json={"error": {"code": "NOT_FOUND", "message": "No record for this fixture."}},
            )
            return
        route.fulfill(status=200, json=data)

    def count(self, method, path):
        return sum(1 for item in self.calls if item[0] == method and item[1] == path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:3100")
    parser.add_argument("--channel", default="msedge" if os.name == "nt" else None)
    parser.add_argument(
        "--start-server",
        action="store_true",
        help="Start and stop the existing standalone build automatically",
    )
    parser.add_argument(
        "--screenshots", type=Path, help="Optional directory for screenshots of fixture records"
    )
    args = parser.parse_args()
    origin = urlsplit(args.base_url)
    if (
        origin.scheme != "http"
        or origin.hostname not in {"127.0.0.1", "localhost", "::1"}
        or origin.path not in {"", "/"}
        or origin.query
        or origin.fragment
        or origin.username
    ):
        parser.error("Use an HTTP loopback origin for these isolated browser checks.")
    base = args.base_url.rstrip("/")
    with standalone_server(base) if args.start_server else nullcontext():
        run_checks(args, base)


def run_checks(args, base):
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    errors = []
    completed = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, channel=args.channel)

        def context(role, width=1440, authenticated=True):
            ctx = browser.new_context(viewport={"width": width, "height": 1000})
            fixture = Fixture(ctx, role, authenticated=authenticated)
            page = ctx.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            return ctx, page, fixture

        ctx, page, fixture = context("customer")
        page.goto(base + "/account")
        expect(page.get_by_label("Full name", exact=True)).to_have_value("Browser Account")
        assert page.request.get(base + "/vendor/bootstrap-5.3.3.min.css").status == 200
        if args.screenshots:
            page.screenshot(path=args.screenshots / "account-desktop.png", full_page=True)
            page.set_viewport_size({"width": 390, "height": 1000})
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.screenshot(path=args.screenshots / "account-mobile.png", full_page=True)
            page.set_viewport_size({"width": 1440, "height": 1000})
        page.get_by_label("Full name", exact=True).fill("Updated Customer")
        page.get_by_role("button", name="Save profile", exact=True).click()
        expect(page.get_by_text("Your profile was saved.", exact=True)).to_be_visible()
        fixture.bad_profile = True
        page.get_by_label("Full name", exact=True).fill("Saved despite lost response")
        page.get_by_role("button", name="Save profile", exact=True).click()
        expect(page.get_by_role("button", name="Save profile", exact=True)).to_be_disabled()
        page.get_by_role("button", name="Reload saved details").click()
        expect(page.get_by_label("Full name", exact=True)).to_have_value(
            "Saved despite lost response"
        )
        expect(page.get_by_role("button", name="Save profile", exact=True)).to_be_enabled()
        assert fixture.count("PATCH", "/customers/me") == 2
        completed.append("profile editing and unconfirmed-write reconciliation")

        page.get_by_label("New email address", exact=True).fill("new@example.com")
        page.get_by_label("Current password", exact=True).fill("Current account password!")
        page.get_by_role("button", name="Send verification link").click()
        expect(
            page.get_by_text(
                "If the address is eligible, a verification link will be sent.", exact=True
            )
        ).to_be_visible()
        assert fixture.profile["email"] == "account@example.com"
        page.goto(base + "/account/verify-email-change?token=" + TOKEN)
        expect(page).to_have_url(base + "/account/verify-email-change")
        assert (
            page.request.get(base + "/account/verify-email-change").headers.get("referrer-policy")
            == "no-referrer"
        )
        assert fixture.count("POST", "/customers/me/email-change/verify") == 0
        page.get_by_role("button", name="Verify email change", exact=True).click()
        expect(
            page.get_by_text("Your email address has been changed and verified.", exact=True)
        ).to_be_visible()
        completed.append("email request and explicit one-time verification")

        page.goto(base + "/account/security")
        expect(page.get_by_role("button", name="Refresh sessions", exact=True)).to_be_enabled()
        expect(page.get_by_role("row").filter(has_text="Firefox")).to_be_visible()
        before_refresh = fixture.count("GET", "/auth/sessions")
        with page.expect_response(
            lambda response: "/auth/sessions?" in response.url and response.request.method == "GET"
        ):
            page.get_by_role("button", name="Refresh sessions", exact=True).click()
        expect(page.get_by_role("row").filter(has_text="Firefox")).to_be_visible()
        assert fixture.count("GET", "/auth/sessions") == before_refresh + 1
        row = page.get_by_role("row").filter(has_text="Firefox")
        row.get_by_role("button", name="Sign out").click()
        page.get_by_role("button", name="Confirm sign out", exact=True).click()
        expect(row.get_by_role("button", name="Sign out")).to_be_disabled()
        page.get_by_role("button", name="Sign out other devices", exact=True).click()
        page.get_by_role("button", name="Confirm sign out", exact=True).click()
        expect(
            page.get_by_text("Other active sessions have been revoked.", exact=True)
        ).to_be_visible()
        assert fixture.count("DELETE", "/auth/sessions/2") == 1
        completed.append("session revocation with confirmation")
        fixture.foreign_profile = True
        page.goto(base + "/account")
        expect(
            page.get_by_text("The account response could not be confirmed.", exact=True)
        ).to_be_visible()
        expect(page.get_by_role("button", name="Save profile", exact=True)).to_have_count(0)
        completed.append("foreign-profile response rejected")
        ctx.close()

        ctx, page, fixture = context("super_admin", 390)
        page.goto(base + "/manager/team")
        page.get_by_label("Full name", exact=True).fill("New Staff")
        page.get_by_label("Staff username", exact=True).fill("new.staff")
        page.get_by_label("Email address", exact=True).fill("newstaff@example.com")
        page.get_by_role("button", name="Create account and send invitation").click()
        expect(page.get_by_text("An invitation has been queued.", exact=True)).to_be_visible()
        assert fixture.count("POST", "/admin/staff") == 1
        row = page.get_by_role("row").filter(has_text="New Staff")
        row.get_by_role("button", name="Manage").click()
        page.get_by_label("New role", exact=True).select_option("inventory")
        page.get_by_role("button", name="Change role", exact=True).click()
        assert fixture.count("PATCH", "/admin/staff/55/role") == 0
        page.get_by_role("button", name="Confirm change", exact=True).click()
        expect(page.get_by_text("Staff change confirmed.", exact=True)).to_be_visible()
        expect(row).to_contain_text("inventory")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        if args.screenshots:
            page.screenshot(path=args.screenshots / "staff-mobile.png", full_page=True)
        page.get_by_role("button", name="Resend invitation", exact=True).click()
        page.get_by_role("button", name="Confirm change", exact=True).click()
        expect(page.get_by_role("button", name="Refresh staff", exact=True)).to_be_enabled()
        assert fixture.count("POST", "/admin/staff/55/resend-invitation") == 1
        before_refresh = fixture.count("GET", "/admin/staff")
        with page.expect_response(
            lambda response: "/admin/staff?" in response.url and response.request.method == "GET"
        ):
            page.get_by_role("button", name="Refresh staff", exact=True).click()
        expect(row).to_contain_text("inventory")
        assert fixture.count("GET", "/admin/staff") == before_refresh + 1
        completed.append(
            "mobile staff invitation, confirmed role change, resend, and single-request refresh"
        )
        page.goto(base + "/manager/auth-events")
        expect(page.get_by_role("cell", name="auth.login.failed", exact=True)).to_be_visible()
        assert "invalid_credentials" not in page.locator("body").inner_text()
        completed.append("restricted authentication event presentation")
        ctx.close()

        ctx, page, fixture = context("support")
        page.goto(base + "/manager/support-assistant")
        expect(
            page.get_by_role("heading", name="SmartStock support agent", exact=True)
        ).to_be_visible()
        page.get_by_role("button", name="Show open support requests", exact=True).click()
        page.get_by_role("button", name="Ask agent", exact=True).click()
        expect(
            page.get_by_text("Found 1 open request. Review its source record.", exact=True)
        ).to_be_visible()
        if args.screenshots:
            page.screenshot(path=args.screenshots / "support-agent.png", full_page=True)
        assert fixture.count("POST", "/admin/assistant/support-message") == 1
        assert fixture.count("POST", "/admin/assistant/message") == 0
        expect(page.get_by_role("link", name="Staff accounts", exact=True)).to_have_count(0)
        page.goto(base + "/manager/assistant")
        expect(
            page.get_by_text("You do not have permission to view this manager section.", exact=True)
        ).to_be_visible()
        completed.append("support agent and management isolation")
        ctx.close()

        ctx, page, _ = context("inventory", 390)
        page.goto(base + "/manager/security")
        expect(page.get_by_role("heading", name="Sign-in sessions", exact=True)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        completed.append("inventory staff session access at mobile width")
        ctx.close()

        ctx, page, fixture = context("customer", authenticated=False)
        page.goto(base + "/accept-staff-invitation?token=" + TOKEN)
        expect(page).to_have_url(base + "/accept-staff-invitation")
        page.get_by_label("New password", exact=True).fill("A strong invited password 123!")
        page.get_by_label("Confirm password", exact=True).fill("A mismatched password 123!")
        page.get_by_role("button", name="Activate staff account", exact=True).click()
        expect(page.get_by_text("The passwords do not match.", exact=True)).to_be_visible()
        assert fixture.count("POST", "/auth/staff/invitation/accept") == 0
        page.get_by_label("Confirm password", exact=True).fill("A strong invited password 123!")
        page.get_by_role("button", name="Activate staff account", exact=True).click()
        expect(
            page.get_by_text("Staff invitation accepted. Sign in to your workspace.", exact=True)
        ).to_be_visible()
        completed.append("staff invitation token and password confirmation")

        page.goto(base + "/account/verify-email-change?token=" + TOKEN)
        expect(page.get_by_role("button", name="Check my session", exact=True)).to_be_visible()
        expect(page).to_have_url(base + "/account/verify-email-change")
        fixture.authenticated = True
        page.get_by_role("button", name="Check my session", exact=True).click()
        expect(page.get_by_role("button", name="Verify email change", exact=True)).to_be_visible()
        assert fixture.count("POST", "/customers/me/email-change/verify") == 0
        page.get_by_role("button", name="Verify email change", exact=True).click()
        expect(
            page.get_by_text("Your email address has been changed and verified.", exact=True)
        ).to_be_visible()
        completed.append("email token retained in memory through a separate sign-in")
        ctx.close()
        browser.close()
    assert not errors, errors
    print(
        json.dumps(
            {
                "scope": "production Next.js with in-browser API fixtures",
                "checks": completed,
                "browser_errors": errors,
                "postgresql": "not exercised",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
