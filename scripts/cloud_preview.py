"""Authenticated loopback-only preview with its own sandbox and private keys."""

import os
import secrets
from pathlib import Path

import uvicorn

if __name__ == "__main__":
    root = Path.home() / ".agentshield" / "cloud-preview"
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    for role in ("operator", "viewer"):
        path = root / (role + ".key")
        if not path.exists():
            with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as key:
                key.write(secrets.token_urlsafe(32))
        os.environ[f"AGENTSHIELD_{role.upper()}_KEY"] = path.read_text().strip()
    os.environ.update(
        AGENTSHIELD_AUTH="on",
        AGENTSHIELD_AUTH_ORIGIN="http://127.0.0.1:8049",
        AGENTSHIELD_LOOPBACK_PREVIEW="1",
        AGENTSHIELD_CLOUD_DATA=str(root),
    )
    uvicorn.run(
        "agentshield.cloud:create_app",
        factory=True,
        host="127.0.0.1",
        port=8049,
        proxy_headers=False,
    )
