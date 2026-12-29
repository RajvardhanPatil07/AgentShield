"""Build a separate staging candidate without contacting a remote environment."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIVE = "https://agentshield-incursion.pages.dev"


def prepare():
    origin = os.environ["STAGING_ORIGIN"]
    ref = os.environ["STAGING_PROJECT_REF"]
    key = os.environ["STAGING_PUBLISHABLE_KEY"]
    if not re.fullmatch(r"https://[a-z0-9.-]+", origin) or origin == LIVE:
        raise ValueError("Use a dedicated HTTPS staging origin")
    if not re.fullmatch("[a-z]{20}", ref) or not re.fullmatch("sb_publishable_[A-Za-z0-9_-]+", key):
        raise ValueError("Expected staging project reference and publishable key")
    url = f"https://{ref}.supabase.co"
    if url in (ROOT / "deploy/portal/config.js").read_text():
        raise ValueError("Staging must have its own Supabase project")
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        tracked = subprocess.check_output(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT
        )
        for raw in tracked.decode().split("\0"):
            if not raw:
                continue
            rel = Path(raw)
            if rel.parts[0] not in (
                "agentshield",
                "deploy",
                "scripts",
                "evidence",
                "pyproject.toml",
                "judge.py",
                "submission",
                "requirements-lock.txt",
                "README.md",
                "LICENSE",
                "docs",
                "tests",
            ):
                continue
            if rel.parts[0] == "submission" and rel.suffix in (".pdf", ".mp4", ".zip", ".html"):
                continue
            src = ROOT / rel
            if not src.is_file() or src.is_symlink():
                continue
            dst = root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
        for rel in ["node_modules", "deploy/portal/node_modules"]:
            (root / rel).symlink_to(ROOT / rel, target_is_directory=True)
        portal = root / "deploy/portal"
        for f in (
            root / "agentshield/dashboard/connection.js",
            root / "agentshield/sandbox/start.py",
            portal / "pages.py",
        ):
            f.write_text(f.read_text().replace(LIVE, origin))
        (portal / "config.js").write_text(
            f"export const url={json.dumps(url)};\nexport const key={json.dumps(key)};\n"
        )
        headers = portal / "public/_headers"
        headers.write_text(
            re.sub(r"https://[a-z]+\.supabase\.co", url, headers.read_text())
            + "\n/*\n  X-Robots-Tag: noindex\n"
        )
        subprocess.run(["sh", "deploy/portal/build.sh"], cwd=root, check=True)
        out = ROOT / "dist/staging"
        out.mkdir(exist_ok=True, parents=True)
        candidate = Path(tempfile.mkdtemp(dir=out, prefix="candidate-"))
        for path in ["dist", "functions", "config.js", "package.json"]:
            src = portal / path
            if src.is_dir():
                shutil.copytree(src, candidate / path)
            else:
                shutil.copyfile(src, candidate / path)
        print(candidate)


if __name__ == "__main__":
    prepare()
