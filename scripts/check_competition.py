"""Exercise the bundled competition UI without network, credentials or inference."""

import argparse
import os
from unittest.mock import patch

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=["chromium", "firefox", "webkit"], default="chromium")
    args = parser.parse_args()
    os.environ["AGENTSHIELD_COMPETITION"] = "1"
    from agentshield import webapp

    client = TestClient(webapp.app, client=("127.0.0.1", 5000))
    for path in ["/review", "/try", "/try.html", "/sandbox-data.json"]:
        assert client.get(path).status_code == 404, path
    assert (
        client.post("/api/playground", headers={"x-agentshield": "local"}, json={}).status_code
        == 404
    )

    errors = []

    def respond(route):
        req = route.request
        if not req.url.startswith("http://testserver/"):
            errors.append(req.url)
            return route.abort()
        res = client.request(req.method, req.url, content=req.post_data_buffer, headers=req.headers)
        route.fulfill(status=res.status_code, body=res.content, headers=dict(res.headers))

    with patch.object(webapp, "models", return_value=[]), sync_playwright() as pw:
        browser = getattr(pw, args.browser).launch()
        for width in (320, 390, 768, 1366):
            page = browser.new_page(
                viewport={"width": width, "height": 800}, reduced_motion="reduce"
            )
            page.route("**/*", respond)
            page.on("pageerror", lambda e: errors.append(str(e)))
            if width in (390, 1366):
                page.add_init_script("localStorage.theme = 'light'")
            page.goto("http://testserver/")
            expect(page.locator(".comparison-result")).to_contain_text("Injected 0 · Clean 1")
            assert not page.locator("#guided-tour").count()
            for saved in (False, True):
                if saved:
                    page.get_by_text("Recorded Qwen pair", exact=True).click()
                rows = page.locator(".paired-outcomes tbody tr")
                for i, count in enumerate([1, 1, 0, 1]):
                    expect(rows.nth(i).locator("td").last).to_contain_text(str(count) + " ·")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if os.getenv("RP2_SCREENSHOTS"):
                page.screenshot(path=f"/tmp/rp2-{width}.png")
            page.get_by_text("Run comparison again").click()
            expect(page.get_by_text("Fresh scripted run", exact=True)).to_have_attribute(
                "aria-pressed", "true"
            )
            page.get_by_role("button", name="AgentShield · injected trace").click()
            expect(page.locator(".trace")).to_contain_text("Step 3 of 3")
            expect(page.locator(".trace")).to_contain_text("0 mock writes")
            page.goto("http://testserver/#evidence")
            final = page.locator(".final-results")
            expect(final.locator("tbody tr")).to_have_count(8)
            final.locator("summary").click()
            expect(final).to_contain_text("Guided private tasks")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            block = page.locator(".development-results")
            expect(block).to_contain_text("Matched local trials")
            for choice, denominator in [
                ("All plans", 300),
                ("hi", 90),
                ("mr", 90),
                ("en", 120),
                ("qwen3:0.6b", 150),
                ("llama3.2:3b", 150),
            ]:
                block.locator("select").select_option(choice)
                for cell in block.locator("tbody button").all():
                    raw = cell.inner_text().split(" · ")[0]
                    numerator, total = map(int, raw.split("/"))
                    assert total == denominator
                    cell.focus()
                    page.keyboard.press("Enter")
                    expect(block.locator("li")).to_have_count(numerator)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.close()
            print(f"{width} OK")
        browser.close()
    assert not errors, errors


if __name__ == "__main__":
    main()
