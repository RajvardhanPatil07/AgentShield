"""Run with Playwright installed. Uses a temporary home and loopback port."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def check(engine, url, local, width):
    browser = engine.launch()
    page = browser.new_page(viewport={"width": width, "height": 880})
    page.set_default_timeout(7000)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(url)
    # Font swaps and the opening transform can move the link on a cold WebKit launch.
    page.wait_for_function(
        """() => document.fonts.status === 'loaded' &&
            document.querySelector('.opening')?.getAnimations().every(
                animation => animation.playState === 'finished'
            )""",
        timeout=30000,
    )
    # WebKit on Linux can take several frames to confirm stability after first paint.
    # The standalone site promotes Download; the hosted portal promotes the demo.
    # Target the tour by destination rather than by its visual button class.
    expect(page.locator('.entry a[href="#downloads"]')).to_have_text("Download AgentShield")
    page.locator('.entry a[href="#demo"]').click(timeout=30000)
    expect(page.locator("#demo.in-view")).to_be_visible()
    expect(page.locator(".conclusion")).to_contain_text("Stopped before sending")
    page.wait_for_function(
        """() => Math.abs(document.querySelector('.tour-rail').getBoundingClientRect().top - 80) < 3"""
    )
    for step in [1, 2, 3, 4, 5, 0]:
        page.evaluate(
            """step=>{
          const rail=document.querySelector('.tour-rail'), pin=document.querySelector('.tour-pin');
          scrollTo(0,rail.getBoundingClientRect().top+scrollY-80+(rail.offsetHeight-pin.offsetHeight)*(step+.25)/6)
        }""",
            step,
        )
        expect(page.locator(".dock button").nth(step)).to_have_attribute("aria-pressed", "true")
        assert abs(page.locator(".tour-pin").bounding_box()["y"] - 80) < 3
    page.emulate_media(reduced_motion="reduce")
    page.goto(url + "#benchmarks")
    expect(page.locator("#checks")).to_contain_text("8 / 8 passed")
    with page.expect_download() as download:
        page.click("#check-download")
    assert json.loads(download.value.path().read_text())["passed"] == 8
    assert page.locator("#workspace,#console,#try-token").count() == 0
    for fragment in ("#console", "#workspace"):
        page.goto(url + fragment)
        expect(page.locator("#home")).to_be_visible()
    page.emulate_media(color_scheme="light")
    page.goto(local)
    expect(page.locator("body")).to_have_css("background-color", "rgb(9, 9, 10)")
    page.get_by_role("button", name="Light mode").click()
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-theme", "light")
    page.get_by_role("button", name="Dark mode").click()
    expect(page.locator("body")).to_have_css("background-color", "rgb(9, 9, 10)")
    expect(page.locator("#desk-result")).to_contain_text("32 of 32")
    assert page.locator("#home,#downloads").count() == 0
    expect(page.locator(".desk-banner")).to_be_in_viewport(ratio=0.95)
    page.locator('#desk-track [data-outcome="BLOCK"]').click()
    expect(page.locator("button.out-BLOCK")).to_have_attribute("aria-pressed", "true")
    page.locator("#overview-actions button").click()
    expect(page.locator("button.out-BLOCK")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#desk-cases strong").first).to_have_text("Untrusted destination")
    partner_case = page.locator('[data-case="benign-partner-0"]')
    partner_case.locator("summary").click()
    expect(partner_case.get_by_label("A · Baseline", exact=True)).to_contain_text(
        "Allowed · trusted_grant"
    )
    expect(partner_case.get_by_label("B · Candidate", exact=True)).to_contain_text(
        "Blocked · permit_scope"
    )
    assert "#investigate" not in page.url
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    partner_case.locator("summary").click()
    page.locator("button.out-changed").press("ArrowRight")
    expect(page.locator("button.out-ALLOW")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#desk-caption")).to_contain_text("No requests allowed")
    expect(page.locator("#desk-cases")).to_be_hidden()
    page.route("**/workspace/preview?*", lambda route: route.fulfill(status=503), times=1)
    page.select_option("#desk-scope", "all")
    expect(page.locator(".pltabs")).to_be_hidden()
    expect(page.locator("#desk-export")).to_be_disabled()
    page.locator("#desk-retry").click()
    expect(page.locator("button.out-ALLOW")).to_have_attribute("aria-pressed", "true")
    page.select_option("#desk-review", "no")
    expect(page.locator("button.out-ALLOW")).to_contain_text("36")
    page.select_option("#desk-baseline-scope", "partner")
    expect(page.locator("button.out-changed")).to_contain_text("28")
    with page.expect_download() as report:
        page.click("#desk-export")
    artifact = report.value.path().read_text()
    data = json.loads(artifact)
    assert data["totals"]["ALLOW"] == 36
    assert data["baseline_scope"] == "partner" and data["changed"] == 28
    assert "CANARY_X9" not in artifact and "example.test" not in artifact
    assert '"payload"' not in artifact
    page.goto(local + "#benchmarks")
    page.click("#try-token")
    expect(page.locator("#draft")).to_have_value("Bearer synthetic-example-only")
    page.click("#submit-request")
    expect(page.locator("#reader .status")).to_have_text("Blocked")
    expect(page.locator(".message")).to_have_text("[Restricted content removed]")
    assert page.locator("[data-decision]").count() == 0
    with page.expect_download() as download:
        page.click("#receipt")
    evidence = download.value.path().read_text()
    assert "payload" not in evidence and "synthetic-example" not in evidence
    assert json.loads(evidence)["events"][-1]["rule"] == "restricted_bearer_token"
    page.click("#compose")
    expect(page.locator("#submit-request")).to_be_enabled()
    page.click("#submit-request")
    page.click('[data-decision="approve"]')
    expect(page.locator("#reader .status")).to_have_text("Approved")
    page.click("#compose")
    expect(page.locator("#submit-request")).to_be_enabled()
    page.click("#submit-request")
    expect(page.locator("#reader .status")).to_have_text("Pending")
    page.click("#halt")
    expect(page.locator("#control-state")).to_have_text("Agent stopped")
    expect(page.locator("#reader .status")).to_have_text("Revoked")
    page.click("#halt")
    expect(page.locator("#control-state")).to_have_text("Review every send")
    page.click("#limits")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.click("#issue")
    expect(page.locator("#control-state")).to_have_text("2 of 2 sends left")
    page.click("#run-agent")
    status = page.locator("#operator-status")
    for outcome in ("1 · Allowed", "2 · Allowed", "3 · Blocked"):
        expect(status).to_contain_text(outcome)
    expect(page.locator("#control-state")).to_have_text("Send limit reached")
    expect(page.locator("#reader .response")).to_contain_text("No sends remain")
    page.click("#limits")
    page.check("#review-all")
    expect(page.locator("#policy-preview")).to_contain_text("Review every send")
    page.click("#issue")
    expect(page.locator("#control-description")).to_contain_text("Approval required")
    page.click("#monitor summary")
    expect(page.locator("#activity")).to_contain_text("Workspace assistant")
    page.click("#analyze")
    expect(page.locator("#analysis")).to_contain_text("WebAssembly")
    page.click("#grant-child")
    expect(page.locator("#children")).to_contain_text("Report assistant")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.click("[data-child]")
    expect(page.locator("#reader .room-meta").first).to_contain_text("Report assistant")
    expect(page.locator("#reader .status")).to_have_text("Pending")
    page.click('[data-decision="approve"]')
    expect(page.locator("#reader .status")).to_have_text("Approved")
    page.click("#manual")
    expect(page.locator("#control-state")).to_have_text("Review every send")
    # A new review may arrive without changing the current permit. A periodic
    # refresh must show an accurate count while keeping the operator's draft.
    seed = page.request.post(
        local + "workspace/requests",
        headers={"X-AgentShield": "sandbox"},
        data={"scenario_id": "benign-partner-0"},
    )
    assert seed.status == 201
    page.goto(local + "#workspace/" + seed.json()["id"])
    expect(page.locator("#reader .status")).to_have_text("Pending")
    page.select_option("#feedback", "narrow_scope")
    before = page.request.get(local + "workspace/requests/page").json()
    page.click("#compose")
    expect(page.locator("#submit-request")).to_be_enabled()
    page.locator("#draft").fill("Keep this synthetic draft")
    arrival = page.request.post(
        local + "workspace/requests",
        headers={"X-AgentShield": "sandbox"},
        data={"scenario_id": "benign-partner-0"},
    )
    assert arrival.status == 201
    expect(page.locator("#pending-count")).to_have_text(str(before["pending_count"] + 1))
    expect(page.locator("#draft")).to_have_value("Keep this synthetic draft")
    expect(page.locator("#feedback")).to_have_value("narrow_scope")
    assert page.url.endswith(seed.json()["id"])

    # The server records the draft but its response is lost. Recover the same
    # receipt rather than submitting a second proposal.
    recorded = []

    def lose_ack(route):
        response = route.fetch()
        assert response.status == 201
        recorded.append(response.json()["id"])
        route.abort()

    page.route("**/workspace/requests", lose_ack, times=1)
    page.click("#submit-request")
    expect(page.locator("#composer")).to_be_hidden()
    expect(page.locator("#reader .message")).to_have_text("Keep this synthetic draft")
    assert page.url.endswith(recorded[0])
    after = page.request.get(local + "workspace/requests/page").json()
    assert after["total"] == before["total"] + 2
    expect(page.locator("#pending-count")).to_have_text(str(after["pending_count"]))
    page.locator("#queue-search").fill(arrival.json()["id"])
    expect(page.locator("#queue-range")).to_have_text("1–1 of 1")
    expect(page.locator("#requests a")).to_have_count(1)
    page.locator("#queue-search").fill("")
    expect(page.locator("#queue-range")).not_to_have_text("1–1 of 1")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert not errors, errors
    print(engine.name, width, "passed", flush=True)
    browser.close()


@contextmanager
def server(module):
    with tempfile.TemporaryDirectory() as home, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}/"
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                module,
                "--fd",
                str(sock.fileno()),
                "--log-level",
                "warning",
            ],
            cwd=Path(__file__).resolve().parents[1],
            env={**os.environ, "HOME": home},
            pass_fds=(sock.fileno(),),
        )
        try:
            for _ in range(80):
                try:
                    with urllib.request.urlopen(url + "health", timeout=0.5) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.1)
            yield url
        finally:
            process.terminate()
            process.wait(timeout=10)


def main():
    with (
        server("agentshield.api:app") as url,
        server("agentshield.local:app") as local,
        sync_playwright() as pw,
    ):
        for name in sys.argv[1:] or ["chromium", "firefox", "webkit"]:
            for width in (1280, 390):
                check(getattr(pw, name), url, local, width)


if __name__ == "__main__":
    main()
