"""Exercise the real integration frontend's ambiguity and timeout behavior in Node."""

import shutil
import subprocess
from pathlib import Path

import pytest


def test_review_delivery_ui_recovers_without_resubmission():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is not installed")
    subprocess.run(
        [node, str(Path(__file__).with_name("review_delivery_ui.cjs"))], check=True, timeout=15
    )
