"""Build the public site from the original animations and synthetic examples."""

import json
from pathlib import Path
from shutil import copyfile

from fastapi.testclient import TestClient

from agentshield.api import app
from agentshield.playground import evaluate
from deploy.portal.pages import resources


def build():
    site = Path("agentshield/site")
    dist = Path("deploy/portal/dist")
    for name in ("try.html", "try.js", "try.css"):
        copyfile(Path("agentshield/web") / name, dist / name)
    cases = {k: evaluate(k) for k in ("private", "redirect", "public")}
    (dist / "sandbox-data.json").write_text(json.dumps({"cases": cases}))
    (dist / "index.html").rename(dist / "account.html")
    for file in site.iterdir():
        if file.suffix in {".css", ".js", ".png", ".woff2", ".txt"}:
            copyfile(file, dist / file.name)
    copyfile("deploy/portal/entry.js", dist / "entry.js")
    html = (site / "index.html").read_text()
    # Keep the Search Console ownership record on the hosted homepage.
    html = html.replace(
        "<head>",
        '<head>\n    <meta name="google-site-verification" content="SAiXUL87ceqZWEUUj3F8eZt5C68eBxxoa4068wXrufs" />',
    )
    html = html.replace("<head>", '<head>\n    <script src="/entry.js"></script>')
    html = html.replace(
        """class="top btn primary compact" href="#downloads"
          ><i data-icon="download"></i>Download""",
        """class="top btn primary compact" href="/account"
          ><i data-icon="shield"></i>Sign in""",
    ).replace(
        'href="#downloads"\n                >Get the app',
        'href="/try"\n                >Try the sandbox',
    )
    archive = next(dist.glob("*/AgentShield.zip")).relative_to(dist)
    html = html.replace('href="/download"', f'href="/{archive}"')
    start = html.index('<footer class="wrap">')
    html = html[:start] + html[html.index("</footer>", start) + len("</footer>") :]
    html = html.replace("Run live demo", "See how it works").replace("Live demo", "Tour")
    html = html.replace(
        'href="#benchmarks">Benchmarks</a>',
        'href="#benchmarks">Benchmarks</a><a href="#downloads">Download</a>',
    )
    html = html.replace(
        "<!-- portal-checksum -->",
        f'<a class="btn" href="/{archive}.sha256">SHA-256 checksum</a>',
    ).replace("in your account and enter", 'in <a href="/account">your account</a> and enter')
    assert html.count('href="/account"') >= 2
    (dist / "index.html").write_text(html)
    # Serve the same public fixtures on Pages without hosting the local runtime.
    with TestClient(app) as client:

        def snapshot(endpoint):
            response = client.get("/" + endpoint)
            response.raise_for_status()
            target = dist / (endpoint + ".json")
            target.parent.mkdir(exist_ok=True)
            target.write_bytes(response.content)
            return response.json()

        for item in snapshot("scenarios"):
            snapshot("investigate/" + item["id"])
        for name in ("evaluation", "security-checks", "comparison"):
            snapshot(name)
    reports = dist / "reports.js"
    reports.write_text(reports.read_text().replace("fetch(path,", 'fetch(path + ".json",'))
    resources(dist, archive)


if __name__ == "__main__":
    build()
