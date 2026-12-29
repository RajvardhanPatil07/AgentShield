"""Build, verify, or smoke-test the downloadable AgentShield ZIP."""

import argparse
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import ProxyHandler, build_opener
from zipfile import BadZipFile, ZipFile

BUNDLE = "AgentShield.zip"
CHECKSUM = f"{BUNDLE}.sha256"
READY = re.compile(r"^AgentShield is ready at (http://127\.0\.0\.1:[0-9]+)/#console$", re.M)


def checksum_line(archive):
    with archive.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    return f"{digest}  {archive.name}"


def build(output):
    from agentshield.api import download

    output.mkdir(parents=True, exist_ok=True)
    archive = output / BUNDLE
    archive.write_bytes(download().body)
    (output / CHECKSUM).write_text(checksum_line(archive) + "\n", encoding="ascii", newline="\n")
    print(f"Built {archive} and {CHECKSUM}")


def verify(output):
    archive = output / BUNDLE
    expected = (output / CHECKSUM).read_text(encoding="ascii").rstrip("\n")
    if checksum_line(archive) != expected:
        raise RuntimeError(f"SHA-256 mismatch for {archive}")
    with ZipFile(archive) as bundle:
        corrupt = bundle.testzip()
        if corrupt is not None:
            raise RuntimeError(f"ZIP integrity check failed for {corrupt}")
    print(f"Verified SHA-256 and ZIP integrity for {archive}")
    return archive


def wait_until_ready(process, log):
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Launcher exited with status {process.returncode}")
        match = READY.search(log.read_text(encoding="utf-8", errors="replace"))
        if match:
            return match[1]
        time.sleep(0.25)
    raise RuntimeError("Launcher did not report readiness within 10 minutes")


def stop_launcher(process):
    if os.name == "nt":
        if process.poll() is None:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                capture_output=True,
                timeout=15,
            )
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            process.kill()
        else:
            os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=5)


def smoke(output, sbom=None):
    archive = verify(output)
    with tempfile.TemporaryDirectory(prefix="agentshield release ") as temporary:
        root = Path(temporary)
        with ZipFile(archive) as bundle:
            bundle.extractall(root)
        extracted = root / "AgentShield"
        env = None
        if sbom is not None:
            from dependency_integrity import prepare

            wheels, env = prepare(root, extracted / "requirements.txt")
        log = root / "launcher.log"
        with log.open("wb") as launcher_log:
            process = subprocess.Popen(
                [sys.executable, "-E", "start.py", "--no-browser"],
                cwd=extracted,
                env=env,
                stdout=launcher_log,
                stderr=subprocess.STDOUT,
                start_new_session=os.name != "nt",
            )
            try:
                base_url = wait_until_ready(process, log)
                opener = build_opener(ProxyHandler({}))
                with opener.open(f"{base_url}/health", timeout=5) as response:
                    if json.load(response) != {"status": "ok", "sandbox": True}:
                        raise RuntimeError("Unexpected health response from the extracted sandbox")
                with opener.open(f"{base_url}/", timeout=5) as response:
                    if "text/html" not in response.headers.get("Content-Type", ""):
                        raise RuntimeError("The extracted launcher did not serve the dashboard")
                print("The extracted launcher installed its dependencies and served the dashboard")
            finally:
                stop_launcher(process)
                print(log.read_text(encoding="utf-8", errors="replace"), end="")
        if sbom is not None:
            from dependency_integrity import check_install, write_sbom

            environment = check_install(root, extracted, wheels)
            write_sbom(archive, sbom, wheels, environment)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "verify", "smoke", "verify-sbom"))
    parser.add_argument("--output", type=Path, default=Path("dist"))
    parser.add_argument("--sbom", type=Path)
    parser.add_argument("--platform", choices=("Linux", "Darwin", "Windows"))
    args = parser.parse_args()
    if args.command == "verify-sbom":
        if args.sbom is None or args.platform is None:
            parser.error("verify-sbom requires --sbom and --platform")
    elif args.platform is not None or (args.sbom is not None and args.command != "smoke"):
        parser.error("--platform is for verify-sbom and --sbom is for smoke or verify-sbom")

    try:
        if args.command == "build":
            build(args.output)
        elif args.command == "smoke":
            smoke(args.output, args.sbom)
        elif args.command == "verify":
            verify(args.output)
        else:
            from dependency_integrity import verify_sbom

            verify_sbom(verify(args.output), args.sbom, args.platform)
    except (
        BadZipFile,
        KeyError,
        OSError,
        RuntimeError,
        ValueError,
        subprocess.SubprocessError,
    ) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
