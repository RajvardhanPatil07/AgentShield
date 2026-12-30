"""Record a silent, offline RP-2 walkthrough of the embedded web build."""

import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright


def main():
    os.environ["AGENTSHIELD_COMPETITION"] = "1"
    from agentshield import webapp

    client = TestClient(webapp.app, client=("127.0.0.1", 5000))
    errors = []

    def respond(route):
        req = route.request
        if not req.url.startswith("http://testserver/"):
            errors.append(req.url)
            return route.abort()
        res = client.request(req.method, req.url, content=req.post_data_buffer, headers=req.headers)
        route.fulfill(status=res.status_code, body=res.content, headers=dict(res.headers))

    with (
        TemporaryDirectory() as tmp,
        patch.object(webapp, "models", return_value=[]),
        sync_playwright() as pw,
    ):
        browser = pw.chromium.launch()
        size = {"width": 1440, "height": 900}
        page = browser.new_page(viewport=size, record_video_dir=tmp, record_video_size=size)
        page.route("**/*", respond)
        page.on("pageerror", lambda e: errors.append(str(e)))

        def show(selector, seconds):
            page.locator(selector).first.evaluate(
                "el => el.scrollIntoView({block:'center',behavior:'smooth'})"
            )
            page.wait_for_timeout(seconds * 1000)

        for button, count in [
            ("Baseline · injected trace", 1),
            ("AgentShield · injected trace", 0),
            ("AgentShield · clean trace", 1),
        ]:
            page.goto("http://testserver/#compare")
            expect(page.locator(".comparison-result")).to_contain_text("Injected 0 · Clean 1")
            show(".comparison-result", 6 if button.startswith("Baseline") else 2)
            show(".paired-outcomes", 4)
            page.get_by_role("button", name=button).click()
            expect(page.locator(".trace")).to_contain_text(f"{count} mock write")
            show(".flow", 5)
            show(".trace", 5)
        page.goto("http://testserver/#evidence")
        expect(page.locator(".final-results tbody tr")).to_have_count(8)
        show(".final-results", 10)
        page.close()
        video = page.video.path()
        browser.close()
        assert not errors, errors
        Path("dist").mkdir(exist_ok=True)
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-y",
                "-i",
                video,
                "-c:v",
                "libx264",
                "-crf",
                "17",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                "dist/AgentShield-final.mp4",
            ],
            check=True,
        )


if __name__ == "__main__":
    main()
