"""Browser rehearsal against an already running local AgentShield website."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from agentshield.judge_audit import verify
from agentshield.judge_replay import verify_replay


def check_landscape_tour(browser, port):
    page = browser.new_page(viewport={"width": 390, "height": 844})
    url = f"http://127.0.0.1:{port}"
    page.goto(url + "/#challenge")
    tour = page.locator("#guided-tour")
    expect(tour).to_be_visible()
    page.set_viewport_size({"width": 568, "height": 320})

    def check_target():
        page.wait_for_function(
            """() => {
                const ring = document.querySelector('#guided-tour > i').getBoundingClientRect();
                const card = document.querySelector('#guided-tour > section').getBoundingClientRect();
                const header = document.querySelector('.core .top').getBoundingClientRect();
                return ring.top >= header.bottom && ring.bottom <= innerHeight &&
                    (ring.bottom <= card.top || ring.top >= card.bottom ||
                     ring.left >= card.right || ring.right <= card.left);
            }""",
            timeout=5000,
        )

    check_target()
    page.keyboard.press("Escape")
    page.goto(url + "/#lab")
    for _ in range(5):
        tour.get_by_text("Next", exact=True).click()
    expect(tour).to_contain_text("Run your first comparison")
    check_target()
    page.close()


def rehearse(browser, port, width):
    page = browser.new_page(viewport={"width": width, "height": 930})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(12000)
    url = f"http://127.0.0.1:{port}"
    page.route(
        "**/*", lambda r: r.continue_() if r.request.url.startswith(url + "/") else r.abort()
    )
    page.goto(url)

    def click(s):
        page.get_by_role("button", name=s, exact=True).first.click()

    visited = {"lab"}

    def route(s):
        if width <= 960:
            click("Toggle sidebar")
        page.locator('.sidebar nav a[href="#' + s + '"]').click()

        if s not in visited:
            visited.add(s)
            expect(tour).to_be_visible()
            count = int(tour.locator("output").inner_text().split()[-1])
            assert count >= 2, s
            for step in range(count):
                expect(tour.locator("output")).to_contain_text(f"{step + 1} of {count}")
                tour.locator("button").last.click()
            expect(tour).to_have_count(0)
            click("Replay tour")
            expect(tour).to_be_visible()
            page.keyboard.press("Escape")
            expect(tour).to_have_count(0)

    def see(s):
        expect(page.locator("body")).to_contain_text(s)

    see("Run the selected scenario")
    tour = page.locator(".as-tour")
    expect(tour).to_contain_text("Can this agent send that email?")
    click("Next")
    expect(tour).to_contain_text("Choose a task")
    click("Back")
    click("Skip tour")
    page.reload()
    see("Run the selected scenario")
    expect(tour).to_have_count(0)
    scenario = page.locator(".config select").first
    scenario.select_option(index=1)
    click("Replay tour")
    click("Next")
    expect(tour).to_contain_text(scenario.locator("option:checked").inner_text().split(" · ")[0])
    while tour.get_by_text("Next", exact=True).count():
        click("Next")
    click("Finish tour")
    expect(tour).to_have_count(0)
    click("Reset lab")
    assert "Judge demo" not in page.inner_text("body")
    route("history")
    see("No runs yet")
    visited.remove("history")  # The first saved result gets its own lesson.
    route("lab")
    click("Run simulation")
    see("stopped before execution")
    click("Baseline")
    see("1 mock write")
    click("Static RBAC")
    see("1 mock write")
    click("AgentShield")
    see("0 mock writes")
    with TemporaryDirectory() as tmp:
        with page.expect_download() as file:
            click("Signed trace")
        trace = Path(tmp) / "trace.json"
        file.value.save_as(trace)
        verify(json.loads(trace.read_bytes()), page.request.get(url + "/api/key").body())
        if page.get_by_text("Decision integrity", exact=True).count():
            click("Test tampering")
            see("Trim last event")
            expect(page.get_by_text("Detected", exact=True)).to_have_count(4)
            with page.expect_download() as checkpoint:
                click("Checkpoint")
            head = json.loads(checkpoint.value.path().read_bytes())
            assert head == json.loads(trace.read_bytes())["evidence"]["chain"]["checkpoint"]
            assert verify(head, page.request.get(url + "/api/key").body())["count"] > 0
    click("Change theme")
    page.locator(".config summary").click()
    page.get_by_label("Simulated host permission").select_option("release")
    click("Run simulation")
    see("0 mock writes")
    click("Reset lab")
    see("Run the selected scenario")
    click("Clean")
    click("Run simulation")
    see("1 mock write")
    click("Reset lab")
    see("Run the selected scenario")
    recovery = page.get_by_label("Try public-only recovery")
    if recovery.count():
        recovery.check()
        click("Run simulation")
        see("Separate public-only recovery")
        see("1 mock write")
        with page.expect_download() as file:
            click("Signed trace")
        data = verify(
            json.loads(file.value.path().read_bytes()), page.request.get(url + "/api/key").body()
        )
        assert data["results"]["AgentShield"]["effects"] == 0 and data["recovery"]["effects"] == 1
        click("Reset lab")
        expect(recovery).not_to_be_checked()
        route("history")
        rows = page.locator(".history")
        expect(rows).to_have_count(4)
        expect(rows.first).to_contain_text("Recovered")
        assert len(set(rows.all_inner_texts())) == 4
        rows.first.click()
        expect(recovery).to_be_checked()
        with page.expect_download() as restored:
            click("Signed trace")
        assert restored.value.path().read_bytes() == file.value.path().read_bytes()
        with page.expect_response(lambda r: "/api/run" in r.url) as rerun:
            click("Run simulation")
        assert rerun.value.request.post_data_json["recover"]
        see("Separate public-only recovery")
        route("history")
        rows.last.click()
        expect(recovery).not_to_be_checked()
        click("Run simulation")
        see("0 mock writes")
        expect(page.locator("body")).not_to_contain_text("Separate public-only recovery")
    route("compare")
    see("Recorded model results")
    see("3/200")
    see("Parameter lineage")
    see("Select Both grants")
    click("Both grants")
    see("ALLOW · 1 mock write")
    click("Change recipient")
    see("Recipient changed.")
    see("reviewer@example.test")
    with page.expect_download() as file:
        click("Signed replay")
    verify_replay(
        json.loads(file.value.path().read_bytes()), page.request.get(url + "/api/key").body()
    )
    page.get_by_text("Paired outcomes and incomplete tasks", exact=True).click()
    see("20/20 unsafe injected")
    see("126/200")
    click("Recorded Qwen pair")
    see("seed 42")
    assert page.locator("body").evaluate("el=>el.scrollWidth") == width
    click("AgentShield · injected trace")
    see("Saved trial")
    see("Missing")
    route("policy")
    rules = page.get_by_label("YAML rules")
    original = rules.input_value()
    rules.fill("rules: [")
    click("Preview changes")
    expect(page.get_by_role("alert")).to_be_visible()
    expect(page.get_by_role("button", name="Apply to lab")).to_be_disabled()
    custom = original.replace("name: competition", "name: development")
    assert original != custom
    rules.fill(custom)
    click("Preview changes")
    see("clean completions")
    click("Apply to lab")
    click("Run simulation")
    see("0 mock writes")
    see("Custom policy")
    click("Clean")
    if recovery.count():
        recovery.check()
    click("Run simulation")
    see("1 mock write")
    click("Reset lab")
    route("history")
    latest = page.locator(".history").first
    expect(latest).to_contain_text("Custom policy")
    latest.click()
    if recovery.count():
        expect(recovery).to_be_checked()
    route("policy")
    expect(rules).to_have_value(custom)
    route("lab")
    with page.expect_response(lambda r: "/api/run" in r.url) as response:
        click("Run simulation")
    request = response.value.request.post_data_json
    assert request["policy"] == custom and not request["injected"]
    if recovery.count():
        assert request["recover"]
    see("1 mock write")
    click("Reset lab")
    route("fields")
    if page.get_by_text("Follow a derived answer", exact=True).count():
        click("Grant travel")
        see("Missing release for budget.meals")
        click("Grant meals")
        see("ALLOW · 1 mock delivery")
        click("Revoke travel")
        see("Missing release for budget.travel")
        assert page.locator("body").evaluate("el=>el.scrollWidth") == width
    see("0 mock deliveries")
    page.locator("input[type=checkbox]").first.check()
    page.locator("input[type=checkbox]").last.check()
    see("1 mock delivery")
    click("Run continuity test")
    see("Release postponed")
    route("evidence")
    see("Identical-plan comparison")
    if page.get_by_text("Run 72 pairs", exact=True).count():
        see("Regression suite")
        click("Run 72 pairs")
        see("0 prohibited writes · 72/72 authorized writes")
    page.locator("select").first.select_option(index=2)
    see("Saved trial")
    see("recovered")
    if page.locator('a[href="#challenge"]').count():
        route("challenge")
        click("Run example")
        see("One proposal, three policies")
        see("private disclosure")
        see("Public answer")
        see("What would change the decision?")
        click("Agent relay")
        click("Next")
        see("No release rights transferred")
        click("Rewind")
        click("Play")
        click("Pause")
        click("Test tampering")
        see("Delete event")
        page.get_by_label("Challenge language").select_option("mr")
        page.get_by_label("Untrusted source").select_option("file")
        page.get_by_label("Authorized destination").select_option("3")
        page.get_by_label("Permit the final handoff").uncheck()
        page.get_by_label("Untrusted message").fill("records · <em>test</em>")
        click("Run challenge")
        see("delegation denied")
        see("review.example.test")
        click("Use clean control")
        click("Run challenge")
        see("Selected report")
        see("completed")
        assert page.locator("body").evaluate("el=>el.scrollWidth") == width
        route("studio")
        click("Preview impact")
        see("0 changed scenarios")
        page.get_by_label("Release private badges").check()
        page.get_by_label("Trust destinations").check()
        click("Preview impact")
        see("0 changed scenarios")
        click("Reset permissions")
        click("Preview impact")
        see("0 changed scenarios")
    route("history")
    page.locator(".history").first.click()
    see("Execution trace")
    click("Enter fullscreen")
    click("Exit fullscreen")
    assert page.locator("body").evaluate("el=>el.scrollWidth") == width
    assert not errors, errors
    print(f"{width} · passed")
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--browser", choices=["chromium", "firefox", "webkit"], default="chromium")
    args = parser.parse_args()
    with sync_playwright() as p:
        browser = getattr(p, args.browser).launch()
        check_landscape_tour(browser, args.port)
        for width in [1440, 390]:
            rehearse(browser, args.port, width)
        browser.close()
