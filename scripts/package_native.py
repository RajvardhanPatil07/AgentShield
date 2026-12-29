"""Build a separate release wheel with a local hash lock and Rust dependency inventory."""

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def build(output):
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as staging:
        subprocess.run(
            [
                sys.executable,
                "-m",
                "maturin",
                "build",
                "--release",
                "--locked",
                "--manifest-path",
                "crates/agentshield-python/Cargo.toml",
                "--interpreter",
                sys.executable,
                "--out",
                staging,
            ],
            cwd=ROOT,
            check=True,
        )
        (wheel,) = Path(staging).glob("agentshield_native-*.whl")
        with ZipFile(wheel) as archive:
            if archive.testzip() or not any(
                name.endswith((".so", ".pyd")) for name in archive.namelist()
            ):
                raise ValueError("Wheel integrity check failed")
        digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
        lock = ROOT / "Cargo.lock"
        dependencies = subprocess.check_output(
            [
                "cargo",
                "tree",
                "--locked",
                "-p",
                "agentshield-python",
                "--edges",
                "normal,build",
                "--prefix",
                "none",
                "--format",
                "{p} {l}",
            ],
            cwd=ROOT,
            text=True,
        )
        inventory = {
            "wheel": wheel.name,
            "sha256": digest,
            "cargo_lock_sha256": hashlib.sha256(lock.read_bytes()).hexdigest(),
            "rustc": subprocess.check_output(["rustc", "--version"], cwd=ROOT, text=True).strip(),
            "dependencies": sorted(
                {
                    line.replace(str(ROOT), ".").removesuffix(" (*)")
                    for line in dependencies.splitlines()
                }
            ),
        }
        wheel.replace(output / wheel.name)
        (output / "inventory.json").write_text(
            json.dumps(inventory, indent=2) + "\n", encoding="utf-8"
        )
        (output / "requirements.txt").write_text(
            f"./{wheel.name} --hash=sha256:{digest}\n", encoding="ascii"
        )
        print(f"Verified {wheel.name} {digest}")


if __name__ == "__main__":
    build(ROOT / "target/native")
