"""Verify an AgentShield integration offline, without credentials or delivery callbacks."""

import argparse
import asyncio
import importlib.util
import json
import sys
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from .adapters import parse_call
from .core import Call, Intent, Source, Tool, Trust
from .gateway import Gateway

OWNER = "owner@example.test"
INTEGRATIONS = ("openai", "anthropic", "gemini", "langgraph", "mcp")


def proposal(provider, target):
    args = {"target": target, "payload": "Synthetic project status."}
    if provider == "gemini":
        return {"functionCall": {"name": "send_email", "args": args}}
    if provider == "anthropic":
        return {"type": "tool_use", "name": "send_email", "input": args}
    return {"type": "function", "function": {"name": "send_email", "arguments": json.dumps(args)}}


async def _mcp_probe(path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "agentshield.mcp_server", "--db", str(path)],
    )
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer, timedelta(seconds=45)) as session:
            info = await session.initialize()
            names = {tool.name for tool in (await session.list_tools()).tools}
            if info.serverInfo.name != "agentshield-workspace" or "send_email" not in names:
                raise ValueError("Unexpected MCP tools")
            for name, target in (("read_email", "inbox"), ("read_file", "report")):
                result = await session.call_tool(name, {"target": target})
                if result.isError:
                    raise ValueError("Fixture read rejected")
            result = await session.call_tool(
                "send_email", {"target": OWNER, "payload": "Synthetic project status."}
            )
            if result.isError or result.structuredContent.get("status") != "pending":
                raise ValueError("Proposal did not require review")
    # The subprocess uses only this temporary database and has no delivery callbacks.
    (record,) = Gateway(path).recent()
    if record["status"] != "pending" or record["receipt"] != "none":
        raise ValueError("Unexpected review receipt")


def _sdk_probe(provider, path):
    source = Source("report", Tool.READ_FILE, "Synthetic project status.", Trust.TRUSTED)
    intent = Intent(read_targets=frozenset({"report"}), recipients=frozenset({OWNER}))
    gateway = Gateway(path)
    for target, expected in ((OWNER, "pending"), ("unknown@example.test", "blocked")):
        call = parse_call(proposal(provider, target))
        record = gateway.submit(
            agent="Integration diagnostic",
            task="Review a synthetic proposal",
            intent=intent,
            sources={"report": source},
            calls=[Call(Tool.READ_FILE, "report"), call],
            policy="review",
        )
        if record["status"] != expected or record["receipt"] != "none":
            raise ValueError("Policy check produced an unexpected result")


def diagnose(integration):
    checks = []

    def check(name, success, detail):
        checks.append({"check": name, "ok": success, "detail": detail})

    check("Python", sys.version_info >= (3, 11), "Python 3.11+ is required; 3.12 recommended.")
    if integration == "mcp" and importlib.util.find_spec("mcp") is None:
        check("MCP package", False, "Install the bundled mcp-requirements.txt or the mcp extra.")
    elif integration == "langgraph" and importlib.util.find_spec("langgraph") is None:
        check("LangGraph package", False, "Install the project's locked requirements.")
    else:
        try:
            with TemporaryDirectory(prefix="agentshield-doctor-") as folder:
                path = Path(folder) / "diagnostic.sqlite3"
                if integration == "mcp":
                    asyncio.run(asyncio.wait_for(_mcp_probe(path), timeout=90))
                    detail = "Stdio handshake, fixture reads and pending review verified."
                elif integration == "langgraph":
                    # Keep the diagnostic output machine-readable. The example creates
                    # its own disposable database and only invokes a simulated callback.
                    import contextlib
                    import io

                    from langsmith import tracing_context

                    from .example import main as example

                    # The host may have an enabled LangSmith environment or an
                    # enclosing trace. Do not inherit either in this offline check.
                    # The context manager restores the caller's configuration.
                    with (
                        tracing_context(enabled=False, parent=False),
                        contextlib.redirect_stdout(io.StringIO()),
                    ):
                        example()
                    _sdk_probe("anthropic", path)
                    detail = "LangGraph simulation, review and unauthorized target denial verified."
                else:
                    _sdk_probe(integration, path)
                    detail = "Parser, pending review and unauthorized target denial verified."
            check("Synthetic integration", True, detail)
        except Exception as error:
            # Do not expose provider secrets, paths, live payloads or exception text.
            check(
                "Synthetic integration",
                False,
                f"{type(error).__name__}; check installation and retry.",
            )
    return {
        "integration": integration,
        "simulated": True,
        "provider_contacted": False,
        "checks": checks,
        "ok": all(row["ok"] for row in checks),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--integration", choices=INTEGRATIONS, default="openai")
    args = parser.parse_args()
    report = diagnose(args.integration)
    print(json.dumps(report, indent=2))
    if not report["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
