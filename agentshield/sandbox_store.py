"""Shared sandbox storage defaults, used by the web console and MCP server."""

from pathlib import Path

from .gateway import Gateway

AGENT = "Workspace assistant"


def sandbox() -> Gateway:
    return Gateway(Path.home() / ".agentshield" / "sandbox-v1.sqlite3")
