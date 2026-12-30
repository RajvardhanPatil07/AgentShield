"""Verify timeout and retry behavior of the actual shared frontend fetch helper."""

import shutil
import subprocess
from pathlib import Path

import pytest


def test_shared_fetch_timeout_and_cached_scenario_recovery():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is not installed; JavaScript behavior requires Node")
    subprocess.run(
        [node, str(Path(__file__).with_name("reports_fetch.cjs"))], check=True, timeout=15
    )


def test_portal_story_manual_choice_survives_focus_scroll_and_resize():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is not installed; JavaScript behavior requires Node")
    subprocess.run(
        [node, str(Path(__file__).with_name("story_scroll.cjs"))], check=True, timeout=15
    )
