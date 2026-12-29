"""Build the developer workspace for the host OS from the locked Rust workspace."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]


def package(*, submission=False):
    binary = "agentshield.exe" if os.name == "nt" else "agentshield"
    subprocess.run(
        ["cargo", "build", "--release", "--locked", "-p", "agentshield-app"], cwd=ROOT, check=True
    )
    exe = ROOT / "target/release" / binary
    subprocess.run([exe, "check", "evidence"], cwd=ROOT, check=True)
    subprocess.run([sys.executable, "scripts/check_suite.py", exe], cwd=ROOT, check=True)
    manifest = json.loads((ROOT / "evidence/manifest.signed").read_bytes())
    names = {
        "docs/native.md",
        "docs/benchmarks/rp2-dev/plans.jsonl",
        "docs/benchmarks/rp2-dev/traces.jsonl.gz",
        "docs/benchmarks/rp2-dev/summary.json",
        "Cargo.toml",
        "Cargo.lock",
        "rust-toolchain.toml",
        "Start AgentShield.command",
        "Start AgentShield.bat",
        "agentshield/lab_policy.yaml",
        "agentshield/site/OFL.txt",
        "submission/fixtures.json",
        "submission/field-qwen3.json",
        "submission/field-llama3.2.json",
        "evidence/judge.pub",
        "evidence/manifest.signed",
        "submission/transformations.json",
        "scripts/check_transformations.py",
        "scripts/native_bundle.py",
        "scripts/check_suite.py",
        "scripts/competition_suite.py",
        "submission/suite/policy.sha256",
        "submission/suite/team.json",
        "submission/suite/suite.pub",
        "submission/suite/qwen3.json",
        "submission/suite/llama3.2.json",
        "submission/suite/script.json",
        "crates/agentshield-app/fixtures.json.gz",
        "tests/contracts/v1/cases.jsonl",
        "agentshield/web/app.js",
        "agentshield/web/app.css",
        "agentshield/web/inter.woff2",
        "agentshield/web/index.html",
        "deploy/portal/public/favicon.svg",
    }
    names.update("evidence/" + n for n in manifest["evidence"])
    for glob in (
        "crates/*/Cargo.toml",
        "crates/*/src/**/*.rs",
        "crates/*/examples/*.rs",
        "crates/*/tests/*.rs",
    ):
        names.update(p.relative_to(ROOT).as_posix() for p in ROOT.glob(glob))
    public = ROOT / "submission/live/live.pub"
    names.add("submission/live/live.pub")
    for model in ("qwen3", "llama3.2"):
        for trial in ("planner-injected", "adaptive-injected", "adaptive-clean"):
            recording = f"submission/live/{model}-{trial}.json"
            subprocess.run([exe, "verify", ROOT / recording, public], cwd=ROOT, check=True)
            names.add(recording)
    for label in ("native-before", "native-round"):
        directory = ROOT / "submission" / label
        subprocess.run([exe, "verify-round", directory], cwd=ROOT, check=True)
        names.update(
            f"submission/{label}/{file}" for file in ("round.pub", "round.jsonl.gz", "summary.json")
        )
    names.update(
        p.relative_to(ROOT).as_posix()
        for p in (ROOT / "docs/benchmarks/rp2-final").rglob("*")
        if p.is_file()
    )
    entries = {name: ROOT / name for name in names}
    entries["bin/" + binary] = exe
    entries["README.md"] = ROOT / "docs/native.md"
    if submission:
        if os.name != "nt":
            target = "x86_64-pc-windows-gnu"
            subprocess.run(
                [
                    "cargo",
                    "build",
                    "--release",
                    "--locked",
                    "-p",
                    "agentshield-app",
                    "--target",
                    target,
                ],
                cwd=ROOT,
                env={
                    **os.environ,
                    "CARGO_TARGET_X86_64_PC_WINDOWS_GNU_LINKER": "x86_64-w64-mingw32-gcc",
                },
                check=True,
            )
            entries["bin/agentshield.exe"] = (
                ROOT / "target" / target / "release" / "agentshield.exe"
            )
        for name in (
            "AgentShield.pdf",
            "Brief.md",
            "Native-demo.mp4",
            "Pitch.html",
            "Presenter.md",
        ):
            entries[f"submission/{name}"] = ROOT / "submission" / name
        out = ROOT / "submission/AgentShield.zip"
    else:
        out = ROOT / "dist/AgentShield-native.zip"
    out.parent.mkdir(exist_ok=True)
    with ZipFile(out.with_suffix(".tmp"), "w", compression=ZIP_DEFLATED) as z:
        for name, path in sorted(entries.items()):
            info = ZipInfo("AgentShield/" + name, (2026, 12, 28, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (
                0o100755 if name.startswith("bin/") or name.endswith(".command") else 0o100644
            ) << 16
            data = path.read_bytes()
            if name.endswith(".bat"):
                data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            z.writestr(info, data, compress_type=ZIP_DEFLATED)
    out.with_suffix(".tmp").replace(out)
    out.with_suffix(".zip.sha256").write_text(
        hashlib.sha256(out.read_bytes()).hexdigest() + f"  {out.name}\n"
    )


if __name__ == "__main__":
    package()
