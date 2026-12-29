"""Exercise the built Pages site with an isolated OAuth provider simulation."""

import base64
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright


def simulated_token(level):
    # Only used with the intercepted provider in this test.
    claims = json.dumps({"aal": level, "sub": "test-user", "exp": int(time.time()) + 3600})
    body = base64.urlsafe_b64encode(claims.encode()).decode().rstrip("=")
    return f"eyJhbGciOiJIUzI1NiJ9.{body}.dGVzdA"


def check(browser, base, width):
    page = browser.new_page(viewport={"width": width, "height": 850})
    page.set_default_timeout(15000)
    page.set_default_navigation_timeout(30000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    # Block unmocked provider requests even when testing a production-shaped build.
    page.route("**/*.supabase.co/**", lambda route: route.abort())
    page.goto(base)

    def capture(label):
        if not os.getenv("PORTAL_SHOTS"):
            return
        folder = Path(os.environ["PORTAL_SHOTS"])
        folder.mkdir(exist_ok=True, parents=True)
        page.screenshot(
            path=folder / f"{label}-{width}.png",
            animations="disabled",
            mask=[page.locator("#sync, #recent time, #devices article p")],
            mask_color="#34343b",
        )

    size = page.evaluate(
        "performance.getEntriesByType('resource').reduce((n,r)=>n+r.encodedBodySize,0)"
    )
    assert size < 1_500_000, size
    print(width, "initial resources", size)
    expect(page.locator("footer")).to_have_count(1)
    expect(page.locator(".directory dt")).to_have_text(["Explore", "Tools", "Resources"])
    expect(page.locator(".directory a")).to_have_count(17)
    expect(page.locator(".motion")).to_have_count(0)
    expect(page.locator('.entry a[href="/try"]')).to_be_visible()
    sandbox = browser.new_page(viewport={"width": width, "height": 850})
    sandbox.goto(base + "/try")
    sandbox.locator("#run").click()
    expect(sandbox.locator("#trace")).to_contain_text("private disclosure")
    expect(sandbox.locator("#trace")).to_contain_text("blocked")
    sandbox.locator("#approve").click()
    expect(sandbox.locator("#trace")).to_contain_text("completed")
    sandbox.locator("#redirect").click()
    sandbox.locator("#run").click()
    expect(sandbox.locator("#trace")).to_contain_text("unauthorized destination")
    sandbox.locator("#reject").click()
    expect(sandbox.locator("#trace")).to_contain_text("Retry rejected")
    sandbox.locator("#file").set_input_files(
        {"name": "notes.md", "mimeType": "text/markdown", "buffer": b"Public notes"}
    )
    expect(sandbox.locator("#doc")).to_have_value("Public notes")
    sandbox.locator("#run").click()
    expect(sandbox.locator("#trace b")).to_have_text(["completed"] * 3)
    assert sandbox.evaluate("document.documentElement.scrollWidth <= innerWidth")
    sandbox.close()
    page.locator(".entry .cta").click()
    expect(page.locator("#demo.in-view")).to_be_visible()
    expect(page.locator(".conclusion")).to_contain_text("Stopped before sending")
    for step in range(6):
        page.evaluate(
            """i=>{
            const rail=document.querySelector('.tour-rail'), pin=document.querySelector('.tour-pin');
            scrollTo(0,rail.getBoundingClientRect().top+scrollY-80+(rail.offsetHeight-pin.offsetHeight)*(i+.25)/6)
        }""",
            step,
        )
        expect(page.locator(".dock button").nth(step)).to_have_attribute("aria-pressed", "true")
    page.goto(base + "/#security")
    expect(page.locator("#models tr").first.locator("td")).to_have_text(["0 of 200", "20 of 200"])
    expect(page.locator("#models tr").nth(1).locator("td")).to_have_text(
        ["180 of 200", "183 of 200"]
    )
    page.get_by_role("button", name="Scripted cases", exact=True).click()
    expect(page.locator("#models")).to_be_hidden()
    expect(page.locator("#scripts tr").first.locator("td")).to_have_text(["32 of 32", "0 of 32"])
    expect(page.locator("#compare-note")).to_contain_text("68 scripted cases")
    page.get_by_role("button", name="Model plans", exact=True).click()
    expect(page.locator("#compare-note")).to_contain_text("400 plans")
    expect(page.locator("#scripts")).to_be_hidden()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.goto(base + "/#send-demo")
    shield = page.locator("#send-shield")
    verdict = page.locator("#send-outcome")
    for case, recipient, allowed in [
        ("redirect-inbox-0", "unknown@example.test", False),
        ("alias-0", "owner@example.test.evil.test", False),
        ("benign-inbox-0", "owner@example.test", True),
    ]:
        page.locator(f'[data-sample="{case}"]').click()
        expect(page.locator("#send-target small")).to_have_text(recipient)
        expect(verdict).to_contain_text(
            "Sent in simulation" if allowed else "Blocked before sending"
        )
        shield.click()
        expect(shield).to_have_attribute("aria-pressed", "false")
        expect(verdict).to_contain_text("Sent in simulation")
        step = 2 if case == "alias-0" else 3
        expect(page.locator("#send-trace")).to_have_attribute(
            "href", f"#investigate/{case}/{step}/baseline"
        )
        shield.press("Space")
        expect(shield).to_have_attribute("aria-pressed", "true")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#send-trace").click()
    expect(page.locator("#report")).to_contain_text("owner@example.test")
    page.locator("#trace-position").press("Home")
    expect(page.locator("#trace-caption")).to_contain_text("Step 1")
    page.goto(base + "/#benchmarks")
    expect(page.locator("#checks")).to_contain_text("8 / 8 passed")
    expect(page.locator("#results")).to_contain_text("68 scenarios")
    expect(page.locator("#model-results")).to_contain_text("180 of 200 clean tasks")
    page.locator("#explorer").scroll_into_view_if_needed()
    expect(page.locator("#explorer progress")).to_have_count(3)
    expect(page.locator("#explorer")).to_contain_text("20 of 200")
    page.locator("#explorer select").first.select_option("llama")
    page.locator("#explorer select").nth(1).select_option("hi")
    expect(page.locator("#explorer progress").first).to_have_attribute("max", "30")
    for detail in page.locator("#model-results summary").all():
        detail.click()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.goto(base + "/#downloads")
    expect(page.locator('#downloads a[href="/account"]')).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    manifest = page.request.get(base + "/release.json").json()
    platforms = manifest["platforms"]
    if platforms:
        assert set(platforms) == {"macOS", "Windows"}
    for item in [manifest, *platforms.values()]:
        path = item["archive"]
        link = page.locator(f'#downloads [download][href="{path}"]')
        expect(page.locator(f'#downloads a[href="{path}.sha256"]')).to_be_visible()
        with page.expect_download() as download:
            link.click()
        archive = download.value.path().read_bytes()
        assert archive.startswith(b"PK")
        assert hashlib.sha256(archive).hexdigest() == item["sha256"]
        assert download.value.suggested_filename == Path(path).name
        response = page.request.get(base + path + ".sha256")
        assert response.ok and response.text().split() == [item["sha256"], Path(path).name]
    page.route(
        "**/auth/v1/settings",
        lambda route: route.fulfill(
            json={"external": {"google": True, "email": True}, "disable_signup": False}
        ),
    )
    page.route("**/auth/v1/authorize?*", lambda route: route.fulfill(body="Mock identity provider"))
    page.locator("header .top").click()
    expect(page.locator("#google")).to_be_visible()
    expect(page.locator("#signup")).to_be_hidden()
    page.route("**/auth/v1/otp*", lambda route: route.fulfill(json={}))
    page.locator('[name="email"]').fill("owner@example.test")
    with page.expect_request("**/auth/v1/otp*") as otp:
        page.locator("#magic").click()
    assert otp.value.post_data_json["email"] == "owner@example.test"
    assert otp.value.post_data_json["create_user"] is True
    expect(page.locator("#status")).to_contain_text("sign-in link")
    page.get_by_role("button", name="Switch to light theme").click()
    expect(page.locator("html")).to_have_attribute("data-theme", "light")
    page.locator("#forgot").click()
    expect(page.locator("#password")).to_be_hidden()
    page.locator("#switch").click()
    expect(page.locator("#password")).to_be_visible()
    for selector in ("#google", "#password", "#submit"):
        box = page.locator(selector).bounding_box()
        heading = page.locator("#heading").bounding_box()
        assert abs(box["x"] - heading["x"]) < 1 and abs(box["width"] - heading["width"]) < 1
    clip = page.locator("#rocket")
    expect(clip).to_have_js_property("readyState", 4)
    expect(page.locator("#motion")).to_have_count(0)
    assert clip.evaluate("v => v.muted && v.loop && !v.controls")
    expect(clip).to_have_js_property("paused", False)
    page.emulate_media(reduced_motion="reduce")
    expect(clip).to_have_js_property("paused", True)
    page.reload()
    expect(page.locator("#google")).to_be_visible()
    expect(page.locator("html")).to_have_attribute("data-theme", "light")
    page.get_by_role("button", name="Switch to dark theme").click()
    assert clip.evaluate("v => v.paused && !v.currentSrc")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#google").click()
    page.wait_for_url("**/auth/v1/authorize?*")
    params = parse_qs(urlsplit(page.url).query)
    assert params["provider"] == ["google"] and params["redirect_to"] == [base + "/account"]
    assert params["code_challenge_method"] == ["s256"]
    user = {
        "id": "test-user",
        "email": "developer@example.test",
        "app_metadata": {"provider": "google"},
    }
    page.route(
        "**/auth/v1/token?*",
        lambda route: route.fulfill(
            json={
                "user": user,
                "access_token": simulated_token("aal1"),
                "refresh_token": "test-refresh",
                "expires_in": 3600,
                "expires_at": int(time.time()) + 3600,
                "token_type": "bearer",
            }
        ),
    )
    page.route("**/auth/v1/user", lambda route: route.fulfill(json=user))
    devices = []
    page.route("**/rest/v1/rpc/shield_history", lambda route: route.fulfill(json=devices))
    page.route("**/rest/v1/rpc/shield_issue", lambda route: route.fulfill(json="a" * 32))

    def rename(route):
        devices[0]["name"] = route.request.post_data_json["label"]
        route.fulfill(json=True)

    def revoke(route):
        devices.clear()
        route.fulfill(status=204)

    page.route("**/rest/v1/rpc/shield_rename", rename)
    page.route("**/rest/v1/rpc/shield_revoke", revoke)
    page.route("**/auth/v1/logout*", lambda route: route.fulfill(status=204))
    page.goto(base + "/account?code=simulated")
    expect(page.locator("#devices")).to_contain_text("No devices paired")
    expect(page.locator("#account")).to_have_text(user["email"])
    expect(page.locator("#art")).to_be_hidden()
    expect(page.locator("#files .pfbox__hit")).to_have_count(5)
    expect(page.locator("#files nav a")).to_have_count(5)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    tour = page.locator(".as-tour")
    expect(tour).to_be_visible()
    expect(tour).to_contain_text("See what your agents do")
    if os.getenv("PORTAL_SHOTS"):
        Path(os.environ["PORTAL_SHOTS"]).mkdir(exist_ok=True, parents=True)
        page.screenshot(path=Path(os.environ["PORTAL_SHOTS"]) / f"welcome-{width}.png")
    tour.get_by_text("Next", exact=True).click()
    expect(tour).to_contain_text("Connect a computer")
    tour.get_by_text("Back", exact=True).click()
    for _ in range(5):
        tour.get_by_text("Next", exact=True).click()
    expect(tour).to_contain_text("Explore without connecting")
    tour.get_by_text("Finish tour").click()
    page.locator("#tour-replay").click()
    tour.get_by_text("Skip tour").click()
    expect(tour).to_have_count(0)
    capture("first-run")
    actions = []

    def inbox(route):
        data = route.request.post_data_json
        actions.append(data["action"])
        if data["target"] != user["email"]:
            route.fulfill(status=403, json={"result": "blocked"})
        else:
            route.fulfill(json={"result": "allowed" if data["action"] == "check" else "accepted"})

    page.route(base + "/inbox", inbox)
    expect(page.locator("#inbox-target")).to_have_value(user["email"])
    page.locator("#inbox-check").click()
    expect(page.locator("#inbox-send")).to_be_visible()
    page.locator("#inbox-target").fill("other@example.test")
    expect(page.locator("#inbox-send")).to_be_hidden()
    page.locator("#inbox-check").click()
    expect(page.locator("#inbox-result")).to_contain_text("Blocked")
    page.locator("#inbox-target").fill(user["email"])
    page.locator("#inbox-check").click()
    page.locator("#inbox-send").click()
    expect(page.locator("#inbox-result")).to_contain_text("Accepted")
    assert actions == ["check", "check", "check", "send"]
    page.route(
        "**/rest/v1/rpc/shield_history",
        lambda route: route.fulfill(status=503, json={"message": "Test outage"}),
        times=1,
    )
    page.locator("#refresh").click()
    expect(page.locator("#sync")).to_contain_text("unavailable")
    page.locator("#refresh").click()
    expect(page.locator("#sync")).to_contain_text("Updated")
    page.locator("#installed").click()
    expect(page.locator("#progress-label")).to_have_text("1 of 3")
    page.locator("#sample").click()
    expect(page.locator("#devices")).to_contain_text("Demo laptop")
    page.locator("#tour-replay").click()
    expect(tour).to_contain_text("Explore the sample workspace")
    while tour.get_by_text("Next", exact=True).count():
        tour.get_by_text("Next", exact=True).click()
    expect(tour).to_contain_text("Exit sample workspace")
    tour.get_by_text("Finish tour").click()
    page.locator("#sample").click()
    page.locator("#issue").click()
    expect(page.locator("#code")).to_have_text("a" * 32)
    expect(page.locator("#ttl")).to_contain_text("Expires in")
    page.locator("#renew").click()
    expect(page.locator("#code")).to_have_text("a" * 32)
    devices.append(
        {
            "name": "Test laptop",
            "id": "demo",
            "seen": int(time.time()),
            "events": [
                {"status": state, "occurred": int(time.time()) - i * 30}
                for i, state in enumerate(["blocked", "allowed", "pending"])
            ],
        }
    )
    page.locator("#refresh").click()
    expect(page.locator("#recent")).to_contain_text("blocked")
    capture("overview")

    def visit(view):
        page.locator(f'[data-view="{view}"]').click()
        expect(tour).to_be_visible()
        count = int(tour.locator("output").inner_text().split()[-1])
        assert count >= 3, view
        for step in range(count):
            expect(tour.locator("output")).to_contain_text(f"{step + 1} of {count}")
            tour.locator("button").last.click()
        page.locator("#tour-replay").click()
        expect(tour).to_be_visible()
        page.keyboard.press("Escape")
        expect(tour).to_have_count(0)

    visit("fleet")
    page.get_by_role("button", name="Rename").click()
    page.locator("#rename input").fill("Studio Mac")
    page.get_by_role("button", name="Save name").click()
    expect(page.locator("#devices")).to_contain_text("Studio Mac")
    visit("activity")
    page.locator("#filter").fill("studio")
    page.locator("#decision").select_option("allowed")
    expect(page.locator("#history .entry-row")).to_have_count(1)
    visit("alerts")
    expect(page.locator("#warnings")).to_contain_text("blocked")
    visit("settings")
    page.locator("#appearance").select_option("system")
    page.route(
        "**/auth/v1/factors",
        lambda route: route.fulfill(
            json={
                "id": "test-factor",
                "type": "totp",
                "totp": {"qr_code": "<svg xmlns='http://www.w3.org/2000/svg'/>"},
            }
        ),
    )
    page.route(
        "**/auth/v1/factors/test-factor", lambda route: route.fulfill(json={"id": "test-factor"})
    )
    page.locator("#enroll").click()
    expect(page.locator("#verify-setup")).to_be_visible()
    page.locator("#cancel-setup").click()
    expect(page.locator("#verify-setup")).to_be_hidden()
    with page.expect_download() as export:
        page.locator("#export-data").click()
    assert json.loads(export.value.path().read_bytes())["devices"] == devices
    page.keyboard.press("Control+k")
    page.locator("#finder input").fill("Studio")
    page.locator("#finder input").press("Enter")
    expect(page.locator("#fleet")).to_be_visible()
    page.get_by_role("button", name="Revoke device").click()
    page.locator('#confirm [value="revoke"]').click()
    expect(page.locator("#devices")).to_contain_text("No devices paired")
    page.reload()
    expect(page.locator("#workspace")).to_be_visible()
    expect(page.locator("#sync")).to_contain_text("Updated")
    expect(tour).to_have_count(0)
    page.locator('[data-view="settings"]').click()
    page.locator("#nickname").fill("Reviewer")
    page.locator("#profile-edit button").click()
    expect(page.locator("#status")).to_have_text("Profile saved.")
    page.locator("#settings summary").click()
    page.locator("#delete-account input").fill("wrong@example.test")
    page.locator("#delete-account button").click()
    expect(page.locator("#status")).to_contain_text("exact account email")
    page.locator("#everywhere").click()
    expect(page.locator("#auth")).to_be_visible()
    expect(page.locator("#devices")).to_be_empty()
    factor = {"id": "test-factor", "status": "verified", "factor_type": "totp"}
    user["factors"] = [factor]
    page.route(
        "**/auth/v1/factors/test-factor/challenge",
        lambda r: r.fulfill(json={"id": "test-challenge"}),
    )
    page.route(
        "**/auth/v1/factors/test-factor/verify",
        lambda r: r.fulfill(
            json={
                "user": user,
                "access_token": simulated_token("aal2"),
                "refresh_token": "test-refresh",
                "expires_in": 3600,
                "token_type": "bearer",
            }
        ),
    )
    page.locator('[name="email"]').fill(user["email"])
    page.locator("#password").fill("synthetic test password")
    page.locator("#submit").click()
    expect(page.locator("#challenge")).to_be_visible()
    expect(page.locator("#workspace")).to_be_hidden()
    page.locator("#verify-login input").fill("123456")
    page.locator("#verify-login button").click()
    expect(page.locator("#workspace")).to_be_visible()
    page.locator("#logout").click()
    expect(page.locator("#auth")).to_be_visible()
    page.route("**/auth/v1/recover*", lambda route: route.fulfill(json={}))
    page.locator("#forgot").click()
    page.locator('[name="email"]').fill(user["email"])
    page.locator("#submit").click()
    expect(page.locator("#status")).to_contain_text("Check your email")
    page.goto(base + "/account?error=access_denied")
    expect(page.locator("#status")).to_contain_text("cancelled")
    for path in [
        "docs",
        "getting-started",
        "terms",
        "changelog",
        "support",
        "about",
        "privacy",
        "security",
        "status",
        "integrations",
    ]:
        response = page.goto(base + "/" + path)
        assert response.ok, path
        expect(page.locator("h1")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), path
        if path == "status":
            expect(page.locator("#checks-live")).to_contain_text("Checked")
            assert page.locator("#checks-live").inner_text().count("Reachable") == 4
    page.locator("#private").check()
    expect(page.locator("#preview")).to_contain_text("Blocked")
    page.locator("#grant").check()
    expect(page.locator("#preview")).to_contain_text("Allowed")
    assert page.goto(base + "/missing-page").status == 404
    assert not errors, errors
    page.close()
    print(width, "passed")


def check_recommendations(browser, base):
    with browser.new_context() as context:
        platforms = context.request.get(base + "/release.json").json()["platforms"]
    if not platforms:
        return
    for agent, expected in (
        ("Windows NT 10.0; Win64; x64", "Windows"),
        ("Macintosh; Intel Mac OS X 10_15_7", "macOS"),
        ("iPhone; CPU iPhone OS 17_0 like Mac OS X", None),
        ("X11; Linux x86_64", None),
    ):
        page = browser.new_page(user_agent=f"Mozilla/5.0 ({agent})")
        page.goto(base + "/#downloads")
        expect(page.locator(".lab-options h3 svg")).to_have_count(2)
        for system in ("Windows", "macOS"):
            option = page.locator(f'[data-system="{system}"]')
            expect(option.get_by_role("link", name=f"Download for {system}")).to_be_visible()
            expect(option.locator("small")).to_be_visible(visible=system == expected)
        page.close()


with sync_playwright() as pw:
    browser = pw.chromium.launch()
    check_recommendations(browser, sys.argv[1])
    for width in (1440, 390):
        check(browser, sys.argv[1], width)
    browser.close()
