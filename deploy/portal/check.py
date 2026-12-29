"""Exercise the built Pages site with an isolated OAuth provider simulation."""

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
    page.goto(base + "/#benchmarks")
    expect(page.locator("#checks")).to_contain_text("8 / 8 passed")
    page.goto(base + "/#downloads")
    with page.expect_download() as download:
        page.locator("#downloads [download]").click()
    assert download.value.path().read_bytes()[:2] == b"PK"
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
    assert clip.evaluate("v => v.muted && v.loop")
    page.get_by_role("button", name="Pause animation").click()
    assert clip.evaluate("v => v.paused")
    page.get_by_role("button", name="Play animation").click()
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
