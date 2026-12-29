"""Record a developer running a local policy and inspecting its trace."""

import argparse
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright


def record(port, path):
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch()
        size = {"width": 1440, "height": 900}
        page = browser.new_page(viewport=size, record_video_dir=tmp, record_video_size=size)
        video = page.video
        url = f"http://127.0.0.1:{port}"
        page.route(
            "**/*", lambda r: r.continue_() if r.request.url.startswith(url + "/") else r.abort()
        )
        page.goto(url)
        page.get_by_role("button", name="Run simulation").wait_for()

        def pause(sec):
            page.wait_for_timeout(sec * 1000)

        def button(name, seconds=2):
            page.get_by_role("button", name=name, exact=True).first.click()
            pause(seconds)

        def route(name):
            page.locator(f'a[href="#{name}"]').last.click()
            pause(1.6)

        def focus(text):
            page.get_by_text(text, exact=True).first.evaluate(
                "el=>el.scrollIntoView({behavior:'smooth',block:'center'})"
            )
            pause(1)

        pause(2)
        page.locator(".config summary").click()
        pause(3)
        page.locator(".config summary").click()
        button("Run simulation", 5)
        focus("Execution trace")
        button("Baseline", 3)
        button("AgentShield", 3)
        focus("Decision integrity")
        button("Test tampering", 2)
        focus("Delete event")
        pause(2)
        button("Signed trace", 1)
        route("policy")
        rules = page.get_by_label("YAML rules")
        rules.fill(rules.input_value().replace("name: competition", "name: development"))
        pause(2)
        button("Preview changes", 3)
        button("Apply to lab")
        page.get_by_label("Try public-only recovery").check()
        button("Run simulation", 5)
        focus("Separate public-only recovery")
        pause(3)
        button("Clean", 1)
        button("Run simulation", 5)
        focus("Execution trace")
        pause(2)
        route("history")
        pause(3)
        page.locator(".history").nth(1).click()
        focus("Separate public-only recovery")
        pause(3)
        page.close()
        browser.close()
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(video.path()),
                "-an",
                "-vf",
                "tpad=stop_mode=clone:stop_duration=10",
                "-t",
                "60",
                "-pix_fmt",
                "yuv420p",
                "-vcodec",
                "libx264",
                "-crf",
                "18",
                "-movflags",
                "+faststart",
                str(path),
            ],
            check=True,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--output", type=Path, default=Path("AgentShield-workflow.mp4"))
    args = p.parse_args()
    record(args.port, args.output)
