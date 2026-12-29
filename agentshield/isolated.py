"""Fail-closed, OS-sandboxed analysis of untrusted text.

Only a small word-count summary crosses the sandbox boundary. The input is
sent over stdin and is never included in errors or returned diagnostics.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

MAX_TEXT_BYTES = 64 * 1024
MAX_OUTPUT_BYTES = 4096
TIMEOUT_SECONDS = 3
_WORKER = r"""
import json, re, sys
mode = sys.argv[1]
if mode == "probe":
    path, port = sys.argv[2], int(sys.argv[3])
    file_blocked = False
    try:
        with open(path, "rb") as stream:
            stream.read(1)
    except OSError:
        file_blocked = True
    network_blocked = False
    try:
        import socket
        with socket.create_connection(("127.0.0.1", port), timeout=0.4):
            pass
    except OSError:
        network_blocked = True
    print(json.dumps({"file_blocked": file_blocked, "network_blocked": network_blocked}))
elif mode == "analyze":
    raw = sys.stdin.buffer.read(65537)
    if len(raw) > 65536:
        raise SystemExit(2)
    text = raw.decode("utf-8", "strict")
    words = re.findall(r"\w+", text, flags=re.UNICODE)
    print(json.dumps({"word_count": len(words), "character_count": len(text)}))
else:
    raise SystemExit(2)
"""


def _sandbox_kind() -> str | None:
    system = platform.system()
    if system == "Darwin" and shutil.which("sandbox-exec"):
        return "macos"
    if system == "Linux" and shutil.which("bwrap"):
        return "linux"
    return None


def _linux_command(args: list[str]) -> list[str]:
    command = ["bwrap", "--die-with-parent", "--new-session", "--unshare-all"]
    for path in ("/usr", "/bin", "/lib", "/lib64", "/usr/local"):
        if os.path.exists(path):
            command += ["--ro-bind", path, path]
    command += ["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--"]
    return command + args


def _mac_profile(probe_path: str) -> str:
    # Python needs its interpreter and standard library. All other file reads,
    # including the benign host-file probe, remain denied by default.
    roots = {
        str(Path(sys.base_prefix).resolve()),
        sys.base_prefix,
        "/System/Library",
        "/usr/lib",
        "/Library/Frameworks",
    }
    allowed = " ".join(f"(subpath {json.dumps(root)})" for root in sorted(roots) if root)
    return (
        "(version 1) (deny default) (allow process*) "
        f"(allow file-read* {allowed}) "
        "(allow sysctl-read)"
        "(allow file-read-metadata)"
    )


def _command(kind: str, mode: str, *args: str) -> list[str]:
    worker = [str(Path(sys.executable).resolve()), "-I", "-S", "-c", _WORKER, mode, *args]
    if kind == "macos":
        # sandbox-exec accepts a profile string, not a shell command.
        return ["sandbox-exec", "-p", _mac_profile(args[0]), *worker]
    return _linux_command(worker)


def _run(kind: str, mode: str, *args: str, input_text: str = "") -> dict | None:
    try:
        result = subprocess.run(
            _command(kind, mode, *args),
            input=input_text.encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=TIMEOUT_SECONDS,
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
            check=False,
        )
        if result.returncode != 0 or len(result.stdout) > MAX_OUTPUT_BYTES:
            return None
        value = json.loads(result.stdout)
        return value if isinstance(value, dict) else None
    except (OSError, subprocess.TimeoutExpired, UnicodeError, ValueError):
        return None


def _verified(kind: str) -> bool:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(0.6)
        port = str(listener.getsockname()[1])
        with tempfile.NamedTemporaryFile() as sentinel:
            sentinel.write(b"agentshield isolation probe")
            sentinel.flush()
            result = _run(kind, "probe", sentinel.name, port)
            if result != {"file_blocked": True, "network_blocked": True}:
                return False
            # A successful connection would be a sandbox escape. Do not accept
            # mere command startup as proof that network isolation is active.
            try:
                listener.accept()
                return False
            except TimeoutError:
                return True
    finally:
        listener.close()


def available() -> bool:
    """Return true only when the host sandbox passes file and network probes."""
    kind = _sandbox_kind()
    return bool(kind and _verified(kind))


def analyze(text: str) -> dict:
    """Return word and character counts for text inside a verified OS sandbox."""
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    if len(text.encode("utf-8")) > MAX_TEXT_BYTES:
        raise ValueError("text exceeds the analysis size limit")
    kind = _sandbox_kind()
    if not kind or not _verified(kind):
        raise RuntimeError("isolated analysis is unavailable")
    result = _run(kind, "analyze", "", input_text=text)
    if result is None or set(result) != {"word_count", "character_count"}:
        raise RuntimeError("isolated analysis failed")
    if any(type(value) is not int or value < 0 for value in result.values()):
        raise RuntimeError("isolated analysis failed")
    return result
