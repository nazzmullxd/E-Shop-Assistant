"""Real-browser demo journeys without API fixtures, a database or external AI.

Every business action operates on the dedicated browser-tab demo state. Any request
to the production API namespace is blocked and makes the acceptance check fail.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from contextlib import nullcontext
from pathlib import Path
from urllib.parse import urlsplit

from browser_account_flows import standalone_server
from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:3000")
    parser.add_argument("--start-server", action="store_true")
    parser.add_argument("--protected", action="store_true")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    base = args.base_url
    target = urlsplit(base)
    if target.path or target.query or target.fragment or target.username or target.password:
        parser.error("base URL must contain only scheme and host[:port]")
    if args.start_server and (
        target.scheme != "http" or target.hostname not in {"localhost", "127.0.0.1"}
    ):
        parser.error("local startup requires HTTP loopback")
    if not args.start_server and target.scheme != "https":
        parser.error("remote checks require HTTPS")
    token = os.environ.get("VERCEL_OIDC_TOKEN") if args.protected else None
    if args.protected and not token:
        parser.error("Run through vercel env run for protected Preview checks")
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    checks, errors, api_calls = [], [], []
    with standalone_server(base) if args.start_server else nullcontext():
        with sync_playwright() as p:
            browser = p.chromium.launch(
                channel="msedge" if os.name == "nt" else None, headless=True
            )
            context = browser.new_context(viewport={"width": 1440, "height": 1000})

            def route_request(route):
                url = urlsplit(route.request.url)
                if url.path.startswith("/api/v1/"):
                    api_calls.append(url.path)
                    route.abort()
                    return
                headers = dict(route.request.headers)
                if token and url.netloc == target.netloc:
                    headers["x-vercel-trusted-oidc-idp-token"] = token
                route.continue_(headers=headers)

            context.route("**/*", route_request)
            page = context.new_page()
            page.set_default_timeout(15_000)
            page.on("pageerror", lambda error: errors.append(type(error).__name__))
            page.on("dialog", lambda dialog: dialog.accept())
            page.goto(base + "/demo")

            def nav(label):
                name = re.compile("^" + re.escape(label) + r"(?:\s*\d+)?$")
                page.get_by_role("navigation", name="Demo navigation").get_by_role(
                    "link", name=name
                ).click()
                expect(page.locator(".demo-breadcrumb strong")).to_have_text(label)

            def role(value):
                page.get_by_role("combobox", name="Demo role").select_option(value)
                expect(page.get_by_role("combobox", name="Demo role")).to_have_value(value)
                # The role selection starts a route transition; wait before the next click.
                view = "shop" if value == "customer" else "dashboard"
                expect(page).to_have_url(
                    re.compile(re.escape(base) + r"/demo\?view=" + view + r"$")
                )
                expect(page.locator(".demo-breadcrumb strong")).to_have_text(
                    "Shop" if value == "customer" else "Overview"
                )

            def record(title):
                return page.locator("article.demo-record").filter(
                    has=page.get_by_role("heading", name=title, exact=True)
                )

            expect(page.get_by_role("heading", name="Good food. Smarter shopping.")).to_be_visible()
            expect(page.locator(".demo-product")).to_have_count(8)
            expect(
                page.get_by_text(
                    (
                        "Shopping, accounts and AI support are unavailable until the "
                        "service is connected."
                    ),
                    exact=False,
                )
            ).to_have_count(0)
            if args.screenshots:
                page.screenshot(path=args.screenshots / "demo-store-desktop.png", full_page=True)
            checks.append("demo entry, local catalog and separate live-service notice")

            rice = page.locator("article.demo-product").filter(
                has=page.get_by_role("heading", name="Premium miniket rice", exact=True)
            )
            rice.get_by_role("button", name="Add to demo cart", exact=True).click()
            page.get_by_label("Search demo products", exact=True).fill("milk")
            expect(page.locator(".demo-product")).to_have_count(1)
            page.get_by_role("button", name="Add to demo cart", exact=True).click()
            nav("Cart & checkout")
            page.get_by_label("Quantity for Premium miniket rice", exact=True).fill("1.25")
            page.get_by_role(
                "button", name="Update quantity for Premium miniket rice", exact=True
            ).click()
            expect(page.locator(".demo-total")).to_contain_text("232.50")
            page.get_by_role("button", name="Place demo order", exact=True).click()
            expect(page.get_by_role("heading", name="Your demo orders", exact=True)).to_be_visible()
            heading = page.locator("article.demo-record h3").first.inner_text()
            order_id = int(re.search(r"#(\d+)", heading).group(1))
            page.reload()
            expect(page.get_by_role("heading", name=f"#{order_id}", exact=True)).to_be_visible()
            checks.append("fractional basket, exact COD quote, checkout and reload persistence")

            role("admin")
            nav("Order fulfilment")
            page.get_by_role("button", name=f"Confirm order #{order_id}", exact=True).click()
            page.get_by_role("button", name=f"Start packing #{order_id}", exact=True).click()
            page.get_by_role(
                "button", name=f"Mark ready for dispatch #{order_id}", exact=True
            ).click()
            role("delivery")
            nav("Delivery")
            page.get_by_label(f"Delivery note for order {order_id}", exact=True).fill(
                "Received by sample customer"
            )
            page.get_by_role("button", name=f"Dispatch demo order #{order_id}", exact=True).click()
            page.get_by_role("button", name=f"Mark demo delivered #{order_id}", exact=True).click()
            role("customer")
            nav("My orders")
            expect(record(f"#{order_id}")).to_contain_text("Delivered")
            expect(record(f"#{order_id}")).to_contain_text("Received by sample customer")
            record("#1002").get_by_role("button", name="Cancel demo order", exact=True).click()
            expect(record("#1002")).to_contain_text("Cancelled")
            checks.append("cross-role fulfilment, delivery tracking and confirmed cancellation")

            nav("My support")
            page.get_by_label("Request subject", exact=True).fill("Demo delivery question")
            page.get_by_label("Support message", exact=True).fill(
                "Please check my sample delivery."
            )
            page.get_by_role("button", name="Open demo request", exact=True).click()
            role("support")
            nav("Support desk")
            ticket = page.locator("article.demo-record").filter(has_text="Demo delivery question")
            ticket.get_by_label(re.compile("Reply to request")).fill("Internal inspection note")
            ticket.get_by_role("checkbox", name="Internal staff note", exact=True).check()
            ticket.get_by_role("button", name="Add demo reply", exact=True).click()
            ticket.get_by_label(re.compile("Reply to request")).fill(
                "Your sample delivery is complete."
            )
            ticket.get_by_role("button", name="Add demo reply", exact=True).click()
            ticket.get_by_role("button", name="Resolve request", exact=True).click()
            nav("Staff assistant")
            page.get_by_role("button", name="Can I access inventory? ↗", exact=True).click()
            expect(page.locator(".demo-chat-assistant").last).to_contain_text(
                "not available to this role"
            )
            expect(
                page.get_by_role("navigation", name="Demo navigation").get_by_role(
                    "link", name="Inventory", exact=True
                )
            ).to_have_count(0)
            role("customer")
            nav("My support")
            expect(
                page.get_by_text("Your sample delivery is complete.", exact=True)
            ).to_be_visible()
            expect(page.get_by_text("Internal inspection note", exact=True)).to_have_count(0)
            checks.append(
                "support conversation, internal-note isolation and support-agent restrictions"
            )

            role("inventory")
            nav("Inventory")
            page.get_by_label("Stock product", exact=True).select_option(label="Fresh whole milk")
            page.get_by_label("Quantity received (1 L bottle)", exact=True).fill("10")
            page.get_by_role("button", name="Receive demo stock", exact=True).click()
            milk = page.locator("details.demo-stock-record").filter(
                has=page.locator("summary").filter(has_text="Fresh whole milk")
            )
            expect(milk.locator("summary")).to_contain_text("16 available")
            nav("Staff assistant")
            page.get_by_role("button", name="What should we reorder? ↗", exact=True).click()
            expect(page.locator(".demo-chat-assistant").last).to_contain_text("Whole wheat bread")
            expect(page.locator(".demo-chat-assistant").last).not_to_contain_text(
                "Fresh whole milk"
            )
            checks.append("batch receipt updates availability and grounded reorder recommendations")

            role("admin")
            nav("Catalog")
            page.get_by_label("New category", exact=True).fill("Beverages")
            page.get_by_role("button", name="Add demo category", exact=True).click()
            page.get_by_label("Product name", exact=True).fill("Demo tea")
            page.get_by_label("Product SKU", exact=True).fill("TEA-DEMO")
            page.get_by_label("Price in BDT", exact=True).fill("120")
            page.get_by_label("Product category", exact=True).select_option("Beverages")
            page.get_by_role("button", name="Create demo product", exact=True).click()
            nav("Inventory")
            page.get_by_label("Stock product", exact=True).select_option(label="Demo tea")
            page.get_by_label("Quantity received (pack)", exact=True).fill("5")
            page.get_by_role("button", name="Receive demo stock", exact=True).click()
            nav("Help articles")
            page.get_by_label("Article title", exact=True).fill("Demo freshness guide")
            page.get_by_label("Article text", exact=True).fill(
                "Keep this sample pantry product in a cool and dry place."
            )
            page.get_by_role("button", name="Save demo draft", exact=True).click()
            article = record("Demo freshness guide")
            article.get_by_role("button", name=re.compile("^Publish article")).click()
            checks.append("category and product creation, receipt and help publication")

            nav("Staff accounts")
            page.get_by_label("Staff full name", exact=True).fill("Demo New Staff")
            page.get_by_label("Staff sample email", exact=True).fill("new.staff@example.com")
            page.get_by_label("Staff role", exact=True).select_option("support")
            page.get_by_role("button", name="Create demo invitation", exact=True).click()
            member = record("Demo New Staff")
            member.get_by_role("button", name="Simulate invitation acceptance", exact=True).click()
            expect(member).to_contain_text("active")
            role("customer")
            page.get_by_label("Search demo products", exact=True).fill("Demo tea")
            expect(page.locator(".demo-product")).to_have_count(1)
            expect(page.get_by_role("button", name="Add to demo cart", exact=True)).to_be_enabled()
            nav("Help centre")
            page.get_by_text("Demo freshness guide", exact=True).click()
            expect(
                page.get_by_text(
                    "Keep this sample pantry product in a cool and dry place.", exact=True
                )
            ).to_be_visible()
            checks.append("simulated staff invitation and customer visibility of published changes")

            nav("Shopping assistant")
            page.get_by_label("Ask demo assistant", exact=True).fill("Show demo freshness guide")
            page.get_by_role("button", name="Send demo message", exact=True).click()
            expect(page.locator(".demo-chat-assistant").last).to_contain_text("cool and dry place")
            expect(page.locator(".demo-chat-assistant").last).to_contain_text("Simulated reply")
            if args.screenshots:
                page.screenshot(
                    path=args.screenshots / "demo-assistant-desktop.png", full_page=True
                )
            nav("My account")
            page.get_by_label("Full name", exact=True).fill("Demo Profile")
            page.get_by_label("Sample email", exact=True).fill("updated@example.com")
            page.get_by_role("button", name="Save demo profile", exact=True).click()
            expect(page.get_by_text("Verification pending", exact=True)).to_be_visible()
            page.get_by_role("button", name="Simulate email verification", exact=True).click()
            expect(page.get_by_text("Email verified in demo", exact=True)).to_be_visible()
            nav("Sessions & audit")
            page.get_by_role("button", name="Revoke sample session", exact=True).click()
            expect(page.get_by_text("Revoked", exact=True)).to_be_visible()
            checks.append(
                "new guidance in assistant answers, profile verification and session revocation"
            )

            page.set_viewport_size({"width": 390, "height": 844})
            for staff_role, labels in [
                ("customer", ["Shop", "Cart & checkout", "Shopping assistant"]),
                ("admin", ["Overview", "Catalog", "Inventory", "Staff accounts"]),
            ]:
                role(staff_role)
                for label in labels:
                    nav(label)
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= window.innerWidth"
                    ), (staff_role, label)
            if args.screenshots:
                nav("Inventory")
                page.screenshot(path=args.screenshots / "demo-inventory-mobile.png", full_page=True)
            checks.append("390px customer and staff layouts without horizontal overflow")

            other = browser.new_context()
            other.route("**/*", route_request)
            second = other.new_page()
            second.goto(base + "/demo?view=orders")
            expect(second.get_by_role("heading", name="#1002", exact=True)).to_be_visible()
            expect(second.get_by_role("heading", name=f"#{order_id}", exact=True)).to_have_count(0)
            other.close()
            blocked = browser.new_context()
            blocked.add_init_script(
                "Object.defineProperty(window, 'sessionStorage', {get(){throw new "
                "DOMException('Blocked', 'SecurityError')}})"
            )
            blocked.route("**/*", route_request)
            blocked_page = blocked.new_page()
            blocked_page.goto(base + "/demo")
            expect(
                blocked_page.get_by_text("Browser storage is unavailable.", exact=False)
            ).to_be_visible()
            blocked_page.get_by_role("button", name="Add to demo cart", exact=True).first.click()
            blocked_page.get_by_role("navigation", name="Demo navigation").get_by_role(
                "link", name=re.compile("^Cart & checkout")
            ).click()
            expect(blocked_page.locator(".demo-cart-line")).to_have_count(1)
            blocked_page.reload()
            expect(
                blocked_page.get_by_text("Your demo basket is empty.", exact=False)
            ).to_be_visible()
            blocked.close()
            checks.append("blocked browser storage keeps the current demo usable")
            page.evaluate("sessionStorage.setItem('unrelated-example', 'keep')")
            page.get_by_role("button", name="Reset demo", exact=True).click()
            expect(page.get_by_role("combobox", name="Demo role")).to_have_value("customer")
            expect(page.locator(".demo-product")).to_have_count(8)
            assert page.evaluate("sessionStorage.getItem('unrelated-example')") == "keep"
            checks.append("browser-context isolation and reset preserves unrelated storage")
            browser.close()
    assert not api_calls, api_calls
    assert not errors, errors
    print(
        json.dumps(
            {
                "scope": "dedicated browser-tab demo",
                "checks": checks,
                "production_api_calls": api_calls,
                "browser_errors": errors,
                "external_ai_calls": "none; deterministic demo replies",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
