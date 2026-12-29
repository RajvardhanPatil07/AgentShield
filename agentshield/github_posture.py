"""Import only security setting states and aggregate GitHub Dependabot counts."""

import argparse
import json
import os
import re
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path


def fetch(path):
    result = subprocess.run(
        ["gh", "api", "--hostname", "github.com", path], capture_output=True, timeout=20
    )
    if result.returncode:
        if b"alerts are disabled" in result.stdout + result.stderr:
            return None
        raise RuntimeError(
            "GitHub request unavailable. Check gh authentication and repository permissions."
        )
    return json.loads(result.stdout)


def inspect(repo):
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repo) or repo.split("/")[1] in {
        ".",
        "..",
    }:
        raise ValueError("Expected owner/repository")
    info = fetch("repos/" + repo)
    settings = info.get("security_and_analysis") or {}
    result = {
        "repo": repo,
        "checked": datetime.now(UTC).isoformat(),
        "settings": {
            key: settings.get(key, {}).get("status", "unknown")
            for key in (
                "secret_scanning",
                "secret_scanning_push_protection",
                "dependabot_security_updates",
            )
        },
    }
    try:
        alerts = fetch(f"repos/{repo}/dependabot/alerts?state=open&per_page=100")
        result["alerts"] = (
            "disabled"
            if alerts is None
            else str(len(alerts)) + ("+" if len(alerts) == 100 else "") + " open"
        )
    except RuntimeError:
        result["alerts"] = "unavailable"
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("repository")
    report = inspect(parser.parse_args().repository)
    folder = Path.home() / ".agentshield"
    folder.mkdir(mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder, mode="w", delete=False) as f:
        json.dump(report, f)
    os.replace(f.name, folder / "github.json")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
