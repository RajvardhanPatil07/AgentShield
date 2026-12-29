"""Start the browser sandbox from an extracted AgentShield download."""

import argparse
import hashlib
import json
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import webbrowser
from contextlib import closing
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

HOST = "127.0.0.1"


def prepare_environment(environment, requirements):
    python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    marker = environment / ".requirements-sha256"
    fingerprint = hashlib.sha256(requirements.read_bytes()).hexdigest()
    environment.mkdir(exist_ok=True)

    # Serialize setup if the launcher is opened twice while pip is still running.
    with closing(sqlite3.connect(environment / ".setup.sqlite3", timeout=120)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        if (
            python.is_file()
            and marker.is_file()
            and marker.read_text(encoding="utf-8") == fingerprint
        ):
            return python

        print("Setting up AgentShield. The first launch needs an internet connection.", flush=True)
        marker.unlink(missing_ok=True)
        try:
            subprocess.run([sys.executable, "-E", "-m", "venv", str(environment)], check=True)
            subprocess.run(
                [
                    str(python),
                    "-I",
                    "-m",
                    "pip",
                    "--disable-pip-version-check",
                    "--require-virtualenv",
                    "install",
                    "--requirement",
                    str(requirements),
                ],
                check=True,
            )
        except subprocess.CalledProcessError as error:
            raise RuntimeError(
                "Setup failed. Check that Python includes venv and pip, check your internet "
                "connection, then open the launcher again."
            ) from error

        marker.write_text(fingerprint, encoding="utf-8")
    return python


def wait_for_health(base_url, stopped):
    opener = build_opener(ProxyHandler({}))
    deadline = time.monotonic() + 30
    while not stopped.is_set() and time.monotonic() < deadline:
        try:
            with opener.open(f"{base_url}/health", timeout=1) as response:
                if json.load(response) == {"status": "ok", "sandbox": True}:
                    return True
        except (OSError, ValueError):
            pass
        stopped.wait(0.1)
    return False


def announce_ready(base_url, no_browser):
    url = f"{base_url}/#console"
    print(f"AgentShield is ready at {url}", flush=True)
    print("Keep this window open while you use AgentShield. Press Ctrl+C to stop it.", flush=True)
    if no_browser:
        return
    try:
        opened = webbrowser.open(url)
    except (OSError, webbrowser.Error):
        opened = False
    if not opened:
        print(f"Open this address in your browser: {url}", flush=True)


def run_server(no_browser):
    os.environ.setdefault("AGENTSHIELD_CLOUD_URL", "https://agentshield-incursion.pages.dev")
    import uvicorn

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind((HOST, 0))
        base_url = f"http://{HOST}:{listener.getsockname()[1]}"
        stopped = threading.Event()
        ready = threading.Event()
        server = uvicorn.Server(uvicorn.Config("agentshield.local:app", proxy_headers=False))

        def show_console():
            if wait_for_health(base_url, stopped):
                ready.set()
                announce_ready(base_url, no_browser)
            elif not stopped.is_set():
                print(
                    "AgentShield did not become ready. Review the server output and retry.",
                    file=sys.stderr,
                )
                server.should_exit = True

        threading.Thread(target=show_console, daemon=True).start()
        try:
            server.run(sockets=[listener])
        finally:
            stopped.set()
    return 0 if ready.is_set() else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-browser", action="store_true", help="print the URL without opening a browser"
    )
    args = parser.parse_args()
    if sys.version_info < (3, 11):  # noqa: UP036 - Users can run the launcher with older Python.
        print(
            "Install Python 3.11 or newer from https://www.python.org/downloads/ and retry.",
            file=sys.stderr,
        )
        return 1

    root = Path(__file__).resolve().parent
    requirements = root / "requirements.txt"
    environment = root / ".agentshield-venv"
    if not requirements.is_file() or not (root / "agentshield" / "local.py").is_file():
        print(
            "Extract the entire AgentShield ZIP into a folder, then open its launcher.",
            file=sys.stderr,
        )
        return 1

    try:
        if Path(sys.prefix).resolve() == environment.resolve():
            return run_server(args.no_browser)
        python = prepare_environment(environment, requirements)
        command = [str(python), "-E", str(root / "start.py")]
        if args.no_browser:
            command.append("--no-browser")
        status = subprocess.call(command, cwd=root)
        if status:
            print(
                "To rebuild the local environment, rename .agentshield-venv and reopen the launcher.",
                file=sys.stderr,
            )
        return status
    except (OSError, RuntimeError, sqlite3.Error) as error:
        print(f"AgentShield could not start. {error}", file=sys.stderr)
        print(
            "Open the launcher from a writable, extracted AgentShield folder and try again.",
            file=sys.stderr,
        )
        return 1
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
