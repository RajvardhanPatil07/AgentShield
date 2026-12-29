"""Explicit submission allowlist. Never package the signing key, environments or delivery services."""

import argparse
import hashlib
import json
from pathlib import Path

from agentshield.judge_audit import keypair, seal
from scripts.native_bundle import package

root = Path(__file__).resolve().parents[1]
folder = root / "evidence"
files = [
    "comparison-qwen-retry.json.gz",
    "comparison-llama-retry.json.gz",
    "adapted.json",
    "comparison-qwen.json.gz",
    "comparison-llama.json.gz",
    "rp2-local.json",
    "transfer.json",
    "performance.json",
    "reliability.json",
    "live-final-qwen.json",
    "live-final-llama.json",
]


def sign():
    key = keypair(Path.home() / ".agentshield" / "judge" / "signing.key")
    manifest = {name: hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in files}
    (folder / "manifest.signed").write_text(json.dumps(seal(manifest, key), indent=2))
    (folder / "judge.pub").write_bytes(key.public_key().public_bytes_raw())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sign", action="store_true")
    args = parser.parse_args()
    if args.sign:
        sign()
    else:
        package(submission=True)
