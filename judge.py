"""Launch the local workspace. Competition mode disables delivery and custom inputs."""

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def check(*, detect_models=True):
    from hashlib import sha256

    from agentshield.judge_audit import verify as verify_seal
    from agentshield.judge_demo import validate_manifest
    from agentshield.judge_holdout import evaluate
    from agentshield.judge_models import models
    from agentshield.judge_pairs import SAMPLE
    from agentshield.judge_pairs import evaluate as adapted
    from agentshield.judge_replay import verify_replay
    from agentshield.lab_evidence import read
    from agentshield.rp2_verify import verify

    validate_manifest(ROOT / "submission/fixtures.json")
    folder = ROOT / "evidence"
    for name in ("llama", "qwen"):
        original = read(folder / f"comparison-{name}.json.gz")
        updated = read(folder / f"comparison-{name}-retry.json.gz")
        if any(original[k] != updated[k] for k in ("fixtures", "model", "policy")):
            raise ValueError("Unmatched models, policy or fixtures")
        if "retry_counts" not in updated or updated["planner_counts"].get("model_error"):
            raise ValueError("Incomplete retry data")
    if adapted(SAMPLE) != json.loads((folder / "adapted.json").read_bytes()):
        raise ValueError("Adapted evidence changed")
    for asset in ("app.js", "app.css", "index.html", "inter.woff2"):
        if not (ROOT / "agentshield" / "web" / asset).is_file():
            raise ValueError(f"Missing website asset {asset}")
    verify(json.loads((folder / "rp2-local.json").read_bytes()))
    if evaluate() != json.loads((folder / "transfer.json").read_bytes()):
        raise ValueError("Transfer evidence changed")
    files = verify_seal(
        json.loads((folder / "manifest.signed").read_text()), (folder / "judge.pub").read_bytes()
    )
    for name, digest in files.items():
        if Path(name).name != name or sha256((folder / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Evidence changed: {name}")
    for model in ("qwen3:0.6b", "llama3.2:3b"):
        path = ROOT / "submission" / f"field-{model.split(':')[0]}.json"
        recording = verify_replay(
            json.loads(path.read_bytes()), (folder / "judge.pub").read_bytes()
        )
        if recording["planner"]["name"] != model:
            raise ValueError("Unexpected field replay planner")
    if not detect_models:
        return
    print(
        "Evidence verified. Local models", models() or "unavailable. Offline walkthrough enabled."
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        check()
    except ImportError:
        sys.exit("Install the locked dependencies first. See docs/judges.md.")
    if args.check:
        return
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", 18791))
        except OSError:
            print("Port 18791 is busy. Opening the offline workspace on another port.")
            sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "agentshield.webapp:app",
            "--no-access-log",
            "--no-proxy-headers",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=ROOT,
        env={
            **os.environ,
            "AGENTSHIELD_COMPETITION": "1",
            "LANGSMITH_TRACING": "false",
            "LANGCHAIN_TRACING_V2": "false",
        },
    )
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for _ in range(100):
            if proc.poll() is not None:
                sys.exit("Dashboard stopped during startup")
            try:
                with opener.open(url + "/api/health", timeout=1) as response:
                    if response.read() == b"ok":
                        print(url)
                        webbrowser.open(url)
                        proc.wait()
                        return
            except OSError:
                pass
            time.sleep(0.2)
        sys.exit("Dashboard startup timed out")
    except KeyboardInterrupt:
        pass
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait()


if __name__ == "__main__":
    main()
