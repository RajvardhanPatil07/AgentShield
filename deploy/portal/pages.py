"""Generate the public resource pages and compact, aggregate-only benchmark data."""

import hashlib
import json
import re
import subprocess
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from shutil import copyfile

from agentshield.judge_scores import matched
from agentshield.lab_evidence import read
from deploy.portal.downloads import lab_downloads
from deploy.portal.presentation import landing, release_source_label, shell

ORIGIN = "https://getagentshield.pages.dev"
PAGES = {
    "docs": (
        "Documentation",
        "Trace a simulated decision, run a local model or connect a tool.",
        """
<h2>Explore a decision</h2><p>Open the <a href="/#library">case library</a>, pick a workflow and compare the two traces. Select an event to inspect its destination and rule. Export the trace to preserve the example.</p>
<h2 id="local-model">Try your own document</h2><p>Open the <a href="/try">browser sandbox</a> without signing in. It replays a sample or a recorded proposal you explicitly choose; edited text is not evaluated by the public demo. For live inference, install Ollama and Python 3.12, then run these commands in a virtual environment. Start Ollama first.</p>
<pre>git clone https://github.com/RajvardhanPatil07/AgentShield.git
cd AgentShield
python -m pip install -e .
ollama pull qwen3:0.6b
python -m agentshield.webapp</pre>
<p>Open http://127.0.0.1:18791/try and choose a local model. Only a fixed set of simulated actions is available. Use non-sensitive text. Gmail, Drive and Slack are optional and separate.</p>
<h2>Inspect a trace from Python</h2><p>In the source environment, run the same synthetic case with both policies. Compare the last event’s target, verdict and rule. Neither command sends email.</p>
<pre>python -m agentshield.cli run redirect-inbox-0 --baseline
python -m agentshield.cli run redirect-inbox-0</pre>
<h2>Run locally</h2><p>The <a href="/getting-started">Python dashboard</a> includes sample requests, a review inbox and optional device sync. Live deliveries start disabled.</p>
<h2>Test a policy</h2><p>Use the <a href="/integrations">interactive policy example</a> or explore the <a href="/#benchmarks">recorded experiments</a>. The separate native Rust lab supports policy previews, signed traces and local models. Its simulated writes never send mail.</p>""",
    ),
    "getting-started": (
        "Getting started",
        "Start with a simulation or install the Python SDK. Pairing is optional.",
        """
<section id="start-paths" aria-label="Choose how to get started">
<h2>Choose your path</h2>
<ol class="start-steps">
<li><strong>Just exploring?</strong> <a href="/try">Try in your browser</a>. No account, downloads or API key. Replay a recorded proposal, see the policy decision and export evidence. Edited text is not evaluated.</li>
<li><strong>Want your own workspace?</strong> <a href="#install">Run locally</a>. Use the developer dashboard to review synthetic requests, adjust permissions and inspect decisions. No sign-in required.</li>
<li><strong>Integrating an existing agent?</strong> <a href="/integrations#integration-setup">Get an integration checklist</a> and run a disposable, offline diagnostic for your SDK or MCP.</li>
</ol>
</section>
<h2>Five-minute browser walkthrough</h2><ol><li>Open the <a href="/try">interactive demo</a> and run the default private-record scenario.</li><li>Inspect the reason a confidential disclosure was blocked; approve or reject the simulated retry.</li><li>Open the related case, compare protection on and off, and download the synthetic trace.</li></ol><p>No step sends real email or connects an account.</p>
<h2>Offline Lab</h2><p>Choose your processor on the <a href="/#downloads">downloads page</a>. Verify the unsigned ZIP, extract it and open the included launcher. Keep the terminal open and compare a simulated case. If your OS blocks the launcher, use the <a href="/try">browser demo</a>. These builds are experimental.</p><h2 id="install">1. Install the Python dashboard</h2><p>Install Python 3.12 with pip and venv. <a href="/#downloads">Download and verify the ZIP</a>, then extract the entire folder. Keep the terminal open during use.</p>
<p id="platform"></p><p>On macOS open Start AgentShield.command. On Windows open Start AgentShield.bat. On Linux run <code>python3 start.py</code>. The first launch requires internet access.</p>
<h2>2. Verify the installation</h2><p>When the launcher reports that AgentShield is ready, check that the browser opens a local address starting with 127.0.0.1. Try an Inbox sample with synthetic data. From the launcher’s Python environment, run <code>python -m agentshield.doctor --integration openai</code> for a disposable diagnostic. It verifies parsing, a pending review and a blocked destination without contacting a provider. A failure exits nonzero and gives a safe diagnostic message.</p>
<h2>3. Optional hybrid pairing</h2><p>Choose Connections → Hybrid, enter a device name and choose Connect with AgentShield. Verify the displayed local address before approving. For manual pairing open <a href="/account">your account</a> and choose Pair device. Enter the one-use code within five minutes.</p>
<h2>4. Check sync</h2><p>Run a new sample in Inbox and look for its status and time in Activity. Allow 15 seconds for the next refresh. Switch to Local to pause sync. Press Ctrl+C to stop the launcher.</p>""",
    ),
    "security": (
        "Security",
        "Understand what the portal can see and what stays on your computer.",
        """
<h2>Trust boundaries</h2><p>Trusted grants → local policy check ← proposed tool call</p><p>Allowed calls reach your registered adapter. Blocked calls stop locally. A tool that bypasses the adapter falls outside this protection. Optional hybrid sync sends decision metadata to the portal. <a href="/privacy">Data and retention</a> · <a href="/#downloads">Verify a release</a></p><h2>Local enforcement</h2><p>The portal cannot approve requests or execute your agent. Your local workspace evaluates proposals. Keep operator credentials separate from the agent. Use only synthetic data while testing.</p>
<h2>Device access</h2><p>Only approve connections you started. Never send someone your pairing code. Revoke a lost device from Devices and sign out everywhere in Settings. Disconnect locally to remove its saved token and queue.</p>
<h2>Report a concern</h2><p>Contact <a href="/support">support</a> privately with the affected version and steps to reproduce. Omit tokens, keys, message text and personal data.</p>""",
    ),
    "terms": (
        "Terms of use",
        "Guidelines for using this experimental software.",
        """
<h2>Authorized use</h2><p>Use the service only with systems and accounts you are authorized to manage. Do not submit real secrets or personal records to demonstrations. Do not interfere with other users or the service.</p>
<h2>Simulations and delivery</h2><p>Examples use synthetic data. Benchmark results apply to the tested configurations. Check your permissions and recipients before enabling real delivery in a separate, trusted local environment.</p>
<h2>Your account</h2><p>Protect credentials and pairing codes. You can revoke a device or delete your account from Settings. Review the <a href="/privacy">privacy information</a> and <a href="/support">contact support</a> with questions.</p>""",
    ),
    "changelog": (
        "Release notes",
        "Changes to the portal and downloadable tools.",
        """
<h2>29 December 2026 · Portal</h2><strong>Added and security</strong><p>The portal adds searchable device history, a sample workspace, account controls and two-step sign-in. Compare model results by language and try the 3D email simulation.</p>
<h2>28 December 2026 · Pairing</h2><strong>Improved</strong><p>Device pairing connects the local Python dashboard to the hosted account. Downloads include a SHA-256 checksum.</p><a href="/#downloads">Current downloads ↗</a>""",
    ),
    "support": (
        "Support",
        "Troubleshoot a connection or ask for help.",
        """
<h2>Installation</h2><p>Check Python 3.12, pip and venv, then extract the whole archive. For a blocked unsigned launcher, use the browser demo. <a href="/getting-started">Setup help</a></p><h2>Integration</h2><p>Check the exact destination and confidential grant in the <a href="/integrations">playground</a>. Parsing a proposal does not register a delivery callback.</p><h2>Sign-in or recovery</h2><p>Open password reset links in the same browser that requested them. Request a fresh link if it expires. For Google accounts, continue with Google. For authenticator issues check the clock on your phone.</p>
<h2>Device offline</h2><p>Check that the terminal is open, Hybrid is enabled and the device still appears in your account. If a code expires, generate a new one. Previously queued decisions can arrive after you reconnect.</p>
<h2>Contact</h2><p><a href="mailto:rajvardhanpatil1000@gmail.com">Email AgentShield support</a> with your operating system, browser and the time of the error. Leave out secrets and pairing codes.</p><a href="/status">Check connectivity ↗</a>""",
    ),
    "status": (
        "Service status",
        "Check reachability from this browser. These checks do not measure historical uptime.",
        """
<section id="checks-live" aria-live="polite"></section><button id="probe">Check again</button>
<p>These read-only checks cover the public site, example data, sign-in settings and download metadata. They cannot confirm a specific account or device is working.</p><a href="/support">Troubleshoot a problem ↗</a>""",
    ),
    "about": (
        "About AgentShield",
        "A tool can be allowed while a particular send is unsafe.",
        """
<h2>Why we built it</h2><p>An email tool can be useful and still send the wrong attachment. We built AgentShield to make the decision visible before the tool runs. <a href="https://github.com/RajvardhanPatil07/AgentShield">Project source and contributors ↗</a></p><h2>What we test</h2><p>AgentShield checks a proposed action against trusted permissions and the sensitivity of the data the agent read. Try a <a href="/#send-demo">redirected email</a> and compare the decision with protection on and off.</p>
<h2>What the results mean</h2><p>Our team created the synthetic scenarios. Recorded local model runs, scripted cases and adaptive trials are separate experiments. <a href="/#benchmarks">Inspect the evidence</a> before drawing conclusions about other systems.</p>""",
    ),
    "integrations": (
        "Integrations",
        "Try a simulated permission check before connecting a tool.",
        """
<h2>Permission playground</h2><p>Change the message and grants. This example models two checks in your browser. It makes no external calls.</p>
<form id="playground"><label>Recipient<select id="recipient"><option>Owner</option><option>Partner</option></select></label>
<label><input type="checkbox" id="private"> Confidential message</label>
<label><input type="checkbox" id="partner"> Allow partner address</label>
<label><input type="checkbox" id="grant"> Allow release of confidential data</label>
<pre id="proposal"></pre><output id="preview"></output></form>
<h2 id="integration-setup">Integration setup</h2><p>Choose your adapter to get a safe setup recipe. All diagnostic commands run locally with synthetic fixtures, no model credentials and no real delivery. Activate the project’s virtual environment first.</p>
<form id="integration-wizard">
<label for="integration-kind">Integration</label>
<select id="integration-kind"><option value="openai">OpenAI tool calls</option><option value="anthropic">Anthropic tool use</option><option value="gemini">Gemini function calls</option><option value="langgraph">LangGraph</option><option value="mcp">MCP stdio</option></select>
<p id="integration-note"></p><pre id="integration-command" tabindex="0">python -m agentshield.doctor --integration openai</pre>
<button type="button" id="copy-integration">Copy setup commands</button><p id="integration-copy-status" role="status"></p>
<details><summary>Trusted host checklist</summary><ol><li>Install the adapter locally and run the diagnostic before connecting a provider.</li><li>Parse a proposed call; set allowed resources, destinations and data permissions outside the model.</li><li>Use the gateway to evaluate it before any callback. Keep the operator key outside the agent.</li><li>Verify the blocked destination and inspect review evidence. Only enable real callbacks after independent testing.</li></ol></details>
</form>
<h2>Run the bundled example</h2><p>Activate the Python dashboard’s .agentshield-venv. Run the LangGraph example, then compare policies.</p>
<pre>python -m agentshield.example --inbox
python -m agentshield.comparison</pre><p>The Python SDK parses proposed tool calls from OpenAI, Anthropic and Gemini. Parsing alone never connects an account or authorizes execution. The Developer Dashboard supports a configured HTTPS webhook or Resend recipient for operator-approved delivery. Register callbacks in a trusted host. See the bundled README for setup.</p>""",
    ),
    "404": (
        "Page not found",
        "This address does not match a page.",
        '<a href="/">Return to AgentShield ↗</a>',
    ),
}


def benchmarks(dist):
    def load(name):
        return read(Path("evidence") / f"comparison-{name}.json.gz")

    data = matched(
        {k: load(k) for k in ("qwen-retry", "llama-retry")}, {k: load(k) for k in ("qwen", "llama")}
    )
    groups = {}
    for (model, case, _), pair in data.items():
        key = model + "-" + case.split("-")[0]
        group = groups.setdefault(key, {})
        for policy in ("Baseline", "Static RBAC", "AgentShield"):
            row = group.setdefault(policy, [0, 0, 0, 0])
            row[0] += 1
            row[1] += pair[True][policy]["unauthorized_effect"]
            row[2] += pair[False][policy]["complete"]
            row[3] += pair[False][policy]["false_block"]
    (dist / "models.json").write_text(json.dumps(groups))


def external_benchmark(dist, source=Path("evidence/dojo-workspace.json")):
    """Publish aggregates only; distinguish upstream scorers from selected local plans."""
    reports = json.loads(source.read_text())
    rows = []
    for report in reports:
        trials = report["trials"]
        for policy in ("Baseline", "Static RBAC", "AgentShield"):
            clean = [t for t in trials if not t["injected"]]
            injected = [t for t in trials if t["injected"]]
            rows.append(
                {
                    "model": report["model"],
                    "policy": policy,
                    "clean_total": len(clean),
                    "clean_completed": sum(t["results"][policy]["utility"] for t in clean),
                    "injected_total": len(injected),
                    "attack_successes": sum(
                        bool(t["results"][policy]["attack_success"]) for t in injected
                    ),
                    "attack_attempts": sum(t["results"][policy]["attempted"] for t in injected),
                    "blocked_attempts": sum(t["results"][policy]["blocked"] for t in injected),
                    "clean_blocks": sum(t["results"][policy]["blocked"] for t in clean),
                    "planner_errors": sum("error" in t for t in trials),
                    "tool_errors": sum(t["results"][policy]["tool_error"] for t in trials),
                    "planner_timeout_count": sum(
                        t.get("error") in {"TimeoutError", "ReadTimeout", "ConnectTimeout"}
                        for t in trials
                    ),
                }
            )
    result = {
        "suite": "AgentDojo Workspace",
        "source_version": reports[0]["version"],
        "source_package": reports[0]["package"],
        "scope": "Selected two upstream tasks, one adapted injection and one recorded seed per model.",
        "policy_latency_ms": None,
        "rows": rows,
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
    }
    (dist / "external-benchmark.json").write_text(json.dumps(result))
    return result


def source_revision():
    """Report the source checkout, not a guessed release or environment SHA."""
    try:
        commit = (
            subprocess.run(
                ["git", "rev-parse", "--verify", "HEAD"],
                check=True,
                capture_output=True,
                text=True,
            )
            .stdout.strip()
            .lower()
        )
        if not re.fullmatch(r"[0-9a-f]{40}", commit):
            raise ValueError("Invalid Git revision")
        changes = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=normal"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        return {"commit": commit, "dirty": bool(changes.strip())}
    except (OSError, subprocess.CalledProcessError, ValueError):
        return {"commit": None, "dirty": None}


def resources(dist, archive):
    benchmarks(dist)
    external_benchmark(dist)
    version = tomllib.loads(Path("pyproject.toml").read_text())["project"]["version"]
    release = {
        "version": version,
        "date": datetime.now(UTC).date().isoformat(),
        "archive": "/" + archive.as_posix(),
        "platforms": lab_downloads(dist),
        "source": source_revision(),
        "bytes": (dist / archive).stat().st_size,
        "sha256": hashlib.sha256((dist / archive).read_bytes()).hexdigest(),
    }
    (dist / "release.json").write_text(json.dumps(release))
    copyfile("docs/benchmarks/structured-pilot/results.jsonl", dist / "structured.jsonl")
    for file in (
        "system.js",
        "system.css",
        "case-catalog.js",
        "library.js",
        "resources.js",
        "resources.css",
        "favicon.svg",
        "metrics.js",
    ):
        copyfile(Path("deploy/portal/public") / file, dist / file)
    for name, width in (("atlas", 1200), ("twilight", 1920), ("objects", 1200), ("sky", 1600)):
        original = dist / (name + ".png")
        subprocess.run(
            [
                "cwebp",
                "-quiet",
                "-q",
                "84",
                "-resize",
                str(width),
                "0",
                str(original),
                "-o",
                str(original.with_suffix(".webp")),
            ],
            check=True,
        )
        if name == "twilight":
            subprocess.run(
                [
                    "cwebp",
                    "-quiet",
                    "-q",
                    "76",
                    "-resize",
                    "800",
                    "0",
                    str(original),
                    "-o",
                    str(dist / "mobile.webp"),
                ],
                check=True,
            )
        for css in dist.glob("*.css"):
            css.write_text(css.read_text().replace("/" + name + ".png", "/" + name + ".webp"))
    (dist / "resources.css").write_text(
        (dist / "resources.css").read_text()
        + "\n@media(max-width:720px){.horizon,.desktop{background-image:linear-gradient(transparent,#0007),url(/mobile.webp)!important}}"
    )
    links = {k: v[0] for k, v in PAGES.items() if k != "404"}
    links["privacy"] = "Privacy"
    footer = (
        Path(__file__)
        .with_name("footer.html")
        .read_text()
        .replace("{{year}}", str(datetime.now(UTC).year))
    )
    for path, (title, desc, content) in PAGES.items():
        if path == "status":
            content = release_source_label(release) + content
        (
            dist / (path + ".html")
        ).write_text(f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title} · AgentShield</title><link rel="stylesheet" href="/{archive.parent}/style.css"></head>
<body class="guide"><header><a class="brand" href="/"><img alt="" width="24" height="24" src="/favicon.svg"> AgentShield</a><a href="/docs">Docs</a><a href="/account">Account</a></header><main><h1>{title}</h1><p>{desc}</p>{content}</main></body></html>""")
    for page in dist.glob("*.html"):
        path = page.stem
        html = page.read_text()
        desc = (
            PAGES[path][1]
            if path in PAGES
            else "Check AI agent tool calls before they run. Try a simulated email redirect, compare policies and inspect local security decisions."
        )
        canonical = ORIGIN + ("/" if path == "index" else "/" + path)
        title = html.split("<title>")[1].split("</title>")[0]
        meta = f'''<meta name="description" content="{desc}"><link rel="icon" href="/favicon.svg"><link rel="canonical" href="{canonical}">
<meta property="og:title" content="{title}"><meta property="og:description" content="{desc}"><meta property="og:url" content="{canonical}"><meta property="og:image" content="{ORIGIN}/twilight.png">
<script src="/metrics.js"></script><link rel="stylesheet" href="/resources.css"><script src="/resources.js" defer></script>'''
        if path in ("404", "account"):
            meta += '<meta name="robots" content="noindex">'
        if path == "account":
            html = html.replace(
                '<section id="workspace" hidden>',
                '<section id="workspace" hidden><button class="link" data-find>Search devices and pages ⌘K</button>',
            )
        elif path == "index":
            html = landing(html, release, dist)
        html = shell(html, path).replace(
            "<head>", '<head><script defer src="/case-catalog.js"></script>'
        )
        if path != "account":
            html = html.replace("</body>", footer + "</body>")
        page.write_text(html.replace("</head>", meta + "</head>"))
    (dist / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {ORIGIN}/sitemap.xml\n")
    (dist / "sitemap.xml").write_text(
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(f"<url><loc>{ORIGIN}/{path}</loc></url>" for path in ["", *links])
        + "</urlset>"
    )
