"""Exercise the built Pages site with an isolated OAuth provider simulation."""

import hashlib
import sys
import time
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright


def check(browser, base, width):
    page = browser.new_page(viewport={"width": width, "height": 850})
    page.set_default_timeout(15000)
    page.set_default_navigation_timeout(30000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base)
    expect(page.locator(".motion")).to_have_count(0)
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
    page.goto(base + "/#benchmarks")
    expect(page.locator("#checks")).to_contain_text("8 / 8 passed")
    expect(page.locator("#results")).to_contain_text("68 scenarios")
    expect(page.locator("#model-results")).to_contain_text("180 of 200 clean tasks")
    for detail in page.locator("#model-results summary").all():
        detail.click()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.goto(base + "/#downloads")
    expect(page.locator('#downloads a[href="/account"]')).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    with page.expect_download() as download:
        page.locator("#downloads [download]").click()
    archive = download.value.path().read_bytes()
    assert archive.startswith(b"PK")
    checksum = page.locator('#downloads a[href$=".sha256"]').get_attribute("href")
    assert checksum == page.locator("#downloads [download]").get_attribute("href") + ".sha256"
    response = page.request.get(base + checksum)
    assert response.ok and response.text().split() == [
        hashlib.sha256(archive).hexdigest(),
        "AgentShield.zip",
    ]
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
                "access_token": "test-token",
                "refresh_token": "test-refresh",
                "expires_in": 3600,
                "expires_at": int(time.time()) + 3600,
                "token_type": "bearer",
            }
        ),
    )
    page.route("**/auth/v1/user", lambda route: route.fulfill(json=user))
    page.route("**/rest/v1/rpc/shield_list", lambda route: route.fulfill(json=[]))
    page.route("**/auth/v1/logout*", lambda route: route.fulfill(status=204))
    page.goto(base + "/account?code=simulated")
    expect(page.locator("#devices")).to_contain_text("No devices paired")
    expect(page.locator("#account")).to_have_text(user["email"])
    expect(page.locator("#art")).to_be_hidden()
    expect(page.locator("#files .pfbox__hit")).to_have_count(5)
    expect(page.locator("#files nav a")).to_have_count(5)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.reload()
    expect(page.locator("#workspace")).to_be_visible()
    page.locator("#logout").click()
    expect(page.locator("#auth")).to_be_visible()
    expect(page.locator("#devices")).to_be_empty()
    page.goto(base + "/account?error=access_denied")
    expect(page.locator("#status")).to_contain_text("cancelled")
    assert not errors, errors
    page.close()
    print(width, "passed")


with sync_playwright() as pw:
    browser = pw.chromium.launch()
    for width in (1440, 390):
        check(browser, sys.argv[1], width)
    browser.close()
