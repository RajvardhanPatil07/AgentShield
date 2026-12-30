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


def _delivery_preflight(folder, check):
    """Exercise the real queue lifecycle, with a fake, in-memory collector."""
    from uuid import uuid4

    from cryptography.fernet import Fernet
    from fastapi import HTTPException

    from .outbox import Outbox, digest

    received = []
    first, uncertain, blocked, exhausted, held = (str(uuid4()) for _ in range(5))
    message = "Synthetic preflight status"

    class DiagnosticOutbox(Outbox):
        def _prepare_dispatch(self, ident, sequence):
            # Fail the local pre-dispatch hook for one synthetic proposal, as a
            # collector prerequisite check would, without loading enterprise code.
            return ident != held and super()._prepare_dispatch(ident, sequence)

        def _deliver(self, ident, text):
            # This override is the only delivery callback, even if the operator
            # has a real AGENTSHIELD_OUTBOX environment variable configured.
            received.append((ident, text))
            if ident == uncertain:
                raise TimeoutError("Simulated uncertain collector acknowledgement")
            return "accepted"

    queue = DiagnosticOutbox(
        folder,
        {
            "tenant": "diagnostic",
            "accounts": {
                "agent": {"role": "agent", "digest": digest("synthetic-agent")},
                "operator": {"role": "operator", "digest": digest("synthetic-operator")},
            },
            "destination": {"kind": "webhook", "url": "https://collector.example.test/receive"},
            "daily_limit": 2,
        },
        Fernet.generate_key(),
    )

    def require(condition):
        if not condition:
            raise ValueError("Unexpected synthetic delivery result")

    def rejected(ident, actor, action, status):
        try:
            queue.decide(actor, ident, action)
        except HTTPException as error:
            require(error.status_code == status)
        else:
            raise ValueError("Unexpected synthetic authorization")

    require(queue.submit("agent", first, message)["status"] == "pending")
    rejected(first, "agent", "approve", 403)
    require(not received)
    check("Independent approval", True, "Pending requests cannot approve themselves.")

    restricted = "Bearer synthetic-example-only"
    require(queue.submit("agent", blocked, restricted)["status"] == "blocked")
    rejected(blocked, "operator", "approve", 409)
    require(not received)
    check("Policy refusal", True, "Restricted synthetic content never reaches the collector.")

    require(queue.decide("operator", first, "approve")["status"] == "accepted")
    require(received == [(first, message)])
    rejected(first, "operator", "approve", 409)
    require(received == [(first, message)])
    check(
        "One approved attempt", True, "Independent approval creates exactly one collector attempt."
    )

    require(queue.submit("agent", held, message)["status"] == "pending")
    require(queue.decide("operator", held, "approve")["status"] == "audit_held")
    rejected(held, "operator", "approve", 409)
    require(received == [(first, message)])
    require(queue.overview()["used"] == 1)
    check(
        "Pre-dispatch hold",
        True,
        "A failed prerequisite never reaches the collector or consumes a reservation.",
    )

    require(queue.submit("agent", uncertain, message)["status"] == "pending")
    require(queue.decide("operator", uncertain, "approve")["status"] == "unknown")
    rejected(uncertain, "operator", "approve", 409)
    rejected(uncertain, "operator", "confirmed", 409)

    # Check the reservation budget before simulating the reconciliation delay.
    # At midnight UTC an aged timestamp may move into the previous day's budget.
    require(queue.submit("agent", exhausted, message)["status"] == "pending")
    rejected(exhausted, "operator", "approve", 409)
    require(received == [(first, message), (uncertain, message)])
    check("Daily reservation budget", True, "An uncertain attempt still consumes a reservation.")

    # Only the disposable record's reservation time is changed to simulate
    # waiting for the reconciliation window; never mutate a real queue.
    with queue.transaction() as db:
        db.execute("UPDATE deliveries SET reserved=reserved-61 WHERE id=?", (uncertain,))
    require(queue.decide("operator", uncertain, "confirmed")["status"] == "confirmed")
    require(received == [(first, message), (uncertain, message)])
    check(
        "Uncertain outcome",
        True,
        "A simulated timeout requires reconciliation and never permits automatic resend.",
    )

    rows = {row["id"]: row for row in queue.overview()["requests"]}
    require("message" not in rows[first] and "message" not in rows[uncertain])
    require("message" not in rows[blocked] and "message" not in rows[held])
    check("Terminal data cleanup", True, "Completed and blocked receipts omit message text.")


def diagnose_delivery():
    """Check delivery readiness locally, without using a configured live provider."""
    checks = []

    def check(name, success, detail):
        checks.append({"check": name, "ok": success, "detail": detail})

    try:
        with TemporaryDirectory(prefix="agentshield-delivery-doctor-") as folder:
            _delivery_preflight(Path(folder), check)
    except Exception as error:
        # Keep user-configured secrets, destinations, and payloads out of reports.
        check(
            "Synthetic delivery preflight",
            False,
            f"{type(error).__name__}; check installation and retry.",
        )
    return {
        "diagnostic": "delivery_preflight",
        "simulated": True,
        "provider_contacted": False,
        "live_provider_verified": False,
        "checks": checks,
        "ok": bool(checks) and all(row["ok"] for row in checks),
        "note": "Disposable queue and fake collector only. Real credentials, connectivity and delivery remain unverified.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--integration", choices=INTEGRATIONS)
    modes.add_argument(
        "--delivery-preflight",
        action="store_true",
        help="Exercise a disposable delivery queue without a real provider.",
    )
    args = parser.parse_args()
    report = (
        diagnose_delivery() if args.delivery_preflight else diagnose(args.integration or "openai")
    )
    print(json.dumps(report, indent=2))
    if not report["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
