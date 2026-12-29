"""Build the public site from the original animations and synthetic examples."""

from pathlib import Path
from shutil import copyfile

from fastapi.testclient import TestClient

from agentshield.api import app


def build():
    site = Path("agentshield/site")
    dist = Path("deploy/portal/dist")
    (dist / "index.html").rename(dist / "account.html")
    for file in site.iterdir():
        if file.suffix in {".css", ".js", ".png", ".woff2", ".txt"}:
            copyfile(file, dist / file.name)
    copyfile("deploy/portal/entry.js", dist / "entry.js")
    html = (site / "index.html").read_text()
    html = html.replace("<head>", '<head>\n    <script src="/entry.js"></script>')
    html = html.replace(
        """class="top btn primary compact" href="#downloads"
          ><i data-icon="download"></i>Download""",
        """class="top btn primary compact" href="/account"
          ><i data-icon="shield"></i>Sign in""",
    ).replace(
        'href="#downloads"\n                >Get the app',
        'href="/account"\n                >Get started',
    )
    archive = next(dist.glob("*/AgentShield.zip")).relative_to(dist)
    html = html.replace('href="/download"', f'href="/{archive}"')
    html = html.replace(
        'href="/docs">API docs', 'href="/privacy">Privacy</a><a href="/account">My devices'
    )
    html = html.replace("Run live demo", "See how it works").replace("Live demo", "Tour")
    html = html.replace(
        'href="#benchmarks">Benchmarks</a>',
        'href="#benchmarks">Benchmarks</a><a href="#downloads">Download</a>',
    )
    html = html.replace(
        "<!-- portal-checksum -->",
        f'<a class="btn" href="/{archive}.sha256">SHA-256 checksum</a>',
    ).replace("in your account and enter", 'in <a href="/account">your account</a> and enter')
    assert html.count('href="/account"') >= 3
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


if __name__ == "__main__":
    build()
