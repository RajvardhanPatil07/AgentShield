"""Run isolated real connection.js behavior without downloading a browser."""

import shutil
import subprocess
from pathlib import Path

import pytest


def test_connection_routes_and_health_indicators():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is not installed; JavaScript behavior requires Node")
    subprocess.run(
        [node, str(Path(__file__).with_name("connection_ui.cjs"))], check=True, timeout=15
    )
