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
    demo_css = dist / "try.css"
    demo_css.write_text(
        "@font-face{font-family:Instrument;src:url(/normal.woff2);font-display:swap}\n"
        "@font-face{font-family:Instrument;font-style:italic;src:url(/italic.woff2);font-display:swap}\n"
        + demo_css.read_text()
    )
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
    archive = next(dist.glob("*/AgentShield.zip")).relative_to(dist)
    html = html.replace('href="/download"', f'href="/{archive}"')
    start = html.index('<footer class="wrap">')
    html = html[:start] + html[html.index("</footer>", start) + len("</footer>") :]
    html = html.replace(
        "<!-- portal-checksum -->",
        f'<a class="btn" href="/{archive}.sha256">SHA-256 checksum</a>',
    ).replace("in your account and enter", 'in <a href="/account">your account</a> and enter')
    assert 'href="/account"' in html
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

        scenarios = snapshot("scenarios")
        for item in scenarios:
            trace = snapshot("investigate/" + item["id"])
            last = trace["protected"]["events"][-1]
            item.update(
                target=last["target"],
                source=" → ".join(p["target"] for p in trace["proposals"][:-1]),
                payload=trace["proposals"][-1]["payload"],
                sensitivity=", ".join(last["taint"]) or "No sensitive context",
                destination="Approved" if last["target_granted"] else "Unapproved",
                before=trace["baseline"]["events"][-1]["verdict"],
                after=last["verdict"],
            )
        (dist / "scenarios.json").write_text(json.dumps(scenarios))
        for name in ("evaluation", "security-checks", "comparison"):
            snapshot(name)
    reports = dist / "reports.js"
    reports.write_text(reports.read_text().replace("fetch(path,", 'fetch(path + ".json",'))
    resources(dist, archive)


if __name__ == "__main__":
    build()
