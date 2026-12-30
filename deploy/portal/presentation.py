"""Shared static markup for the public portal only."""

import re
from pathlib import Path

from .downloads import download_panel
from .installers import native_links


def fragment(name):
    return Path(__file__).with_name(name + ".html").read_text()


def release_source_label(release):
    source = release.get("source", {})
    commit = source.get("commit")
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        return '<p id="source-revision">Source revision unavailable (source-only build).</p>'
    url = f"https://github.com/RajvardhanPatil07/AgentShield/commit/{commit}"
    if source.get("dirty") is False:
        state = "Clean checkout."
    else:
        state = "Local changes present; this build may differ from the commit."
    return (
        f'<p id="source-revision">Source commit <a href="{url}" title="{commit}">'
        f"{commit[:12]}</a>. {state}</p>"
    )


def downloads(html, release, dist):
    start = html.index("<h1>Downloads</h1>") + len("<h1>Downloads</h1>")
    end = html.index("</section>", html.index("Investigation evidence", start))
    panels = re.findall(r'<article class="panel">(.*?)</article>', html[start:end], re.S)
    action = panels[0][panels[0].index("<shield-actions") :].replace(
        "Download ZIP", "Download Python workspace"
    )
    offline = (
        download_panel(release["platforms"])
        if release["platforms"]
        else "<article><h2>Offline Lab</h2>No builds included in this checkout.</article>"
    )
    setup = ""
    for panel in panels:
        heading, content = panel.split("</h2>", 1)
        title = heading.split(">")[-1].strip()
        if "Download ZIP" in content:
            content = content.split("<shield-actions")[0]
            title = "Ollama, webhooks, Resend and operator approval"
        setup += f"<details><summary>{title}</summary>{content}</details>"
    return (
        html[:start]
        + f"""
    <p>Portal build v{release["version"]} · {release["date"]} · Experimental software · <a href="/changelog">Release notes</a></p>
    {release_source_label(release)}
    <p class="choice"><a href="#downloads/lab-downloads">Offline Lab ↓</a>　<a href="#downloads/dashboard">Python dashboard ↓</a></p>
    <section class="products">{offline}
    <article id="dashboard"><h2>Developer Dashboard</h2>
    <p>Integrate agents with the Python SDK, inspect local requests and optionally monitor paired devices in <a href="/account">your account</a>.</p>
    <strong>Python 3.12 · pip and venv</strong>
    <p>macOS, Windows or Linux · Python source ZIP · {release["bytes"] / 1e6:.2f} MB. Processor support depends on Python and its dependencies. Internet required for setup.</p>
    <p class="warning">Unsigned workspace archive</p>{action}
    <code class="digest">{release["sha256"]}</code>
    <p>Extract the folder and follow the <a href="/getting-started">Python quickstart</a>. Local use needs no account.</p></article></section>
    {native_links(dist)}
    <h2>Verify before opening</h2>
    <p>Compare the entire SHA-256 digest with the checksum file. A match checks file integrity only. If your system blocks an unsigned app, keep its protections enabled.</p>
    <details><summary>Verify a ZIP on macOS, Linux or Windows</summary>
    <p>In the download folder, substitute the name of your ZIP.</p>
    <pre>shasum -a 256 AgentShield.zip</pre><pre>sha256sum AgentShield.zip</pre><pre>Get-FileHash .\\AgentShield.zip -Algorithm SHA256</pre></details>
    <p id="release"></p><h2>Setup and integrations</h2>{setup}
    <a href="/support">Troubleshoot installation →</a>"""
        + html[end:]
    )


def landing(html, release, dist):
    html = downloads(html, release, dist)
    html = html.replace('<link rel="stylesheet" href="/library.css" />', "")
    html = html.replace('id="send-shield" aria-label="AgentShield protection"', 'id="send-shield"')
    html = html.replace('aria-label="AgentShield protection"', 'aria-label="Shield on"')
    html = html.replace(
        "<head>",
        '<head><link rel="preload" href="/normal.woff2" as="font" type="font/woff2" crossorigin>'
        '<link rel="preload" href="/mobile.webp" as="image" media="(max-width:720px)" fetchpriority="high">'
        '<link rel="preload" href="/twilight.webp" as="image" media="(min-width:721px)" fetchpriority="high">',
    )
    html = html.replace(
        "last ten decision statuses and times", "recent decision statuses and times"
    )
    html = html.replace("What’s in the separate Rust lab?", "Offline Lab features")
    html = html.replace(
        "It wrongly blocked 3 clean tasks.\n            Invalid plans count toward the totals.\n          </p>",
        """The clean baseline completed 183 of 200 tasks. AgentShield wrongly blocked 3 of 200 (1.5%). Four injected proposals were invalid and remain in the denominator. Both models ran 50 pairs with seeds 42 and 43.</p>
    <details><summary>Recheck the recorded trials</summary><p>From a source checkout with the Python dependencies installed, validate the saved comparison archives.</p>
    <pre>python -m agentshield.lab_evidence evidence/comparison-*.json.gz</pre></details>""",
    )
    html = html.replace(
        "Only AgentShield ran in this test.",
        """Both rounds used AgentShield. The earlier round completed 88 of 100 clean and 68 of 100 injected tasks. In the revised round, the models each ran 50 pairs. No authorized action was wrongly blocked on the 100 clean tasks. <a href="https://github.com/RajvardhanPatil07/AgentShield/blob/main/docs/native.md#native-adaptive-results">Native results and verification ↗</a>""",
    )
    html = html.replace(
        "related examples cannot establish protection on unseen tasks.",
        """related examples cannot establish protection on unseen tasks. In the full native source checkout with the binary built, verify the three bundled reports.</p>
    <pre>python3 scripts/check_suite.py ./bin/agentshield</pre><p><a href="https://github.com/RajvardhanPatil07/AgentShield/tree/main/submission/suite">Regression suite ↗</a>""",
    )
    html = html.replace(
        '<div id="results"',
        '<details><summary>Reproduce the scripted tests</summary><p>No model is involved. Run from the Python source checkout. Download the measured breakdown below.</p><pre>python -m agentshield.cli evaluate --check</pre></details><div id="results"',
    )

    html = html.replace(
        "Connect an agent</summary>", "Connect an agent with the Python SDK</summary>"
    )
    html = html.replace(
        "Start on your laptop</summary>", 'Developer Dashboard setup</summary><p id="platform"></p>'
    )

    start = html.index('<div class="intro-label">')
    end = html.index('<div class="tour-rail">')
    html = (
        html[:start]
        + """
    <h1><span>Your agents.</span> <span class="parcel" aria-hidden="true"><span class="atlas art-mail"></span><span class="atlas art-plane"></span><span class="atlas art-file"></span></span> <em>Your rules.</em></h1>
    <p>AgentShield checks what your AI agents read and where they send data. It blocks unauthorized calls before registered tools run.</p>
    <div class="entry"><a class="cta btn primary large" href="/try"><i data-icon="play"></i>Try interactive demo</a>
    <a class="inbox-link btn large" href="#downloads"><i data-icon="download"></i>Download AgentShield</a></div>
    <small>Recorded demo · No account needed<span class="separator" aria-hidden="true">　·　</span><a href="https://github.com/RajvardhanPatil07/AgentShield">View on GitHub ↗</a></small>
    </div>"""
        + html[end:]
    )
    start = html.index('<p class="narrative">')
    end = html.index('<section id="security"')
    report = html[html.index('<article class="rp"') : end]
    report = report.replace("RP-2 FINAL", "MODEL TRIALS").replace(
        "57 disclosures.<br /><em>All stopped.</em>", "Security and<br><em>completion.</em>"
    )
    # Keep the measured rows shared with the standalone sandbox.
    models = html.index('<tbody id="models">', end)
    rows = html[models : html.index("</tbody>", models) + len("</tbody>")]
    comparison = fragment("comparison").replace("<!-- recorded plans -->", rows)
    html = (
        html[:start]
        + fragment("overview")
        + comparison
        + html[html.index('<div id="library">', end) :]
    )
    html = html.replace('<div id="library"></div>', fragment("learn"))
    html = html.replace(
        '<section id="investigate"',
        '<section id="library" hidden></section><section id="investigate"',
    )
    html = html.replace(
        '<section id="rp-results"', fragment("research") + '<section id="rp-results"'
    ).replace(
        'aria-label="Final model trials"></section>',
        'aria-label="Final model trials">' + report + "</section>",
    )
    html = (
        html.replace(
            '<details class="planner-pilot">', '<details id="structured" class="planner-pilot">'
        )
        .replace(
            "New experiment · Structured planning with Llama 3.2",
            "Structured planning · Llama 3.2 3B",
        )
        .replace(
            "The full RP-2 results above remain unchanged.",
            'Seed 42. Both planners used protection. This pilot measures completion only. <a href="/structured.jsonl">Paired data</a> · Run <code>python -m scripts.check_structured</code> with local Ollama.',
        )
    )
    html = html.replace(
        "<p>\n          Scripted sandbox scenarios",
        '<h2 id="scripted">Can fixed tool calls pass the policy?</h2><p>Scripted sandbox scenarios',
    )
    html = html.replace(
        "<h2>Recorded local model tests</h2>",
        '<h2 id="recorded">What changed on 400 recorded plans?</h2><section id="explorer"></section><a href="/models.json">Aggregated data</a> · <a href="https://github.com/RajvardhanPatil07/AgentShield/tree/main/evidence">Recorded evidence ↗</a>',
    )
    for key, label in [("recovery", "How the Rust"), ("regression", "What the 360")]:
        html = html.replace(
            "<details>\n            <summary>" + label, f'<details id="{key}"><summary>' + label
        )
    return html.replace("Skip tour", "Compare outcomes")


def shell(html, path):
    nav = fragment("navigation")
    if path == "index":
        nav = nav.replace('href="/#', 'href="#')
    if path == "account":
        nav = nav.replace('<a class="signin" href="/account">Sign in</a>', "")
        html = html.replace("<header>", nav + "<header>").replace(
            '<section id="social">',
            '<p>Sign in for device monitoring and synced decision history. <a href="/try">Try the demo</a> or run locally without an account.</p><section id="social">',
        )
    else:
        html = re.sub(r"<header>.*?</header>", lambda _: nav, html, count=1, flags=re.S)
    if path == "privacy":
        html = html.replace("<body>", '<body class="guide">').replace(
            "<h2>Browsing",
            "<p>Local message content stays on your computer. Pairing stores up to 1,000 recent decision records per device. Revoke a device to delete its remote history.</p><h2>Browsing",
        )
    return html.replace("<main>", '<main id="content" tabindex="-1">').replace(
        "</head>",
        '<link rel="stylesheet" href="/system.css"><script defer src="/system.js"></script>'
        '<link rel="stylesheet" href="/magnetic.css"><script defer src="/magnetic.js"></script></head>',
    )
