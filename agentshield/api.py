from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import FastAPI
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

from .auth import install_auth
from .samples import response_policy, samples

app = FastAPI(title="AgentShield demo")
install_auth(app)
app.middleware("http")(response_policy)
app.include_router(samples)

ROOT = Path(__file__).parent
FILES = (
    "__init__.py",
    "workspace.py",
    "sandbox_store.py",
    "doctor.py",
    "policy_replay.py",
    "gateway.py",
    "auth.py",
    "operations.py",
    "github_posture.py",
    "isolated.py",
    "wasm.py",
    "live.py",
    "budget.py",
    "spend.py",
    "outbox.py",
    "setup_delivery.py",
    "delivery.py",
    "dashboard/deliveries.js",
    "mcp_server.py",
    "sandbox/mcp-requirements.txt",
    "comparison.py",
    "adapters.py",
    "example.py",
    "core.py",
    "engines/__init__.py",
    "engines/reference.py",
    "engines/native.py",
    "checks.py",
    "privacy.py",
    "evaluation.py",
    "fixtures.py",
    "runner.py",
    "trace.py",
    "cli.py",
    "sandbox/README.md",
    "sandbox/plans.json",
    "sandbox/requirements.txt",
    "samples.py",
    "local.py",
    "hybrid.py",
    "dashboard/connection.js",
    "dashboard/connection.css",
    "site/style.css",
    "site/replay.js",
    "site/replay.css",
    "site/reports.js",
    "site/inter.woff2",
    "site/normal.woff2",
    "site/instrument-OFL.txt",
    "dashboard/twilight.webp",
    "dashboard/overview.css",
    "dashboard/pin-ui-LICENSE.txt",
    "site/OFL.txt",
    "site/objects.png",
    "dashboard/console.js",
    "dashboard/harbor.js",
    "dashboard/harbor.css",
    "dashboard/console.css",
    "dashboard/workspace.js",
    "dashboard/workspace.css",
    "dashboard/index.html",
    "dashboard/desktop.js",
)


@app.get("/download")
def download() -> Response:
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as bundle:
        for name in FILES:
            bundle.write(ROOT / name, "AgentShield/agentshield/" + name)
        for name in (
            "README.md",
            "requirements.txt",
            "start.py",
            "Start AgentShield.command",
            "Start AgentShield.bat",
        ):
            bundle.write(ROOT / "sandbox" / name, "AgentShield/" + name)
    return Response(
        buffer.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="AgentShield.zip"'},
    )


app.mount("/", StaticFiles(directory=ROOT / "site", html=True), name="site")
