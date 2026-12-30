"""Serve synthetic AgentShield workspace tools over local MCP stdio."""

import argparse
import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool as MCPTool

from .core import Call, Runtime, Tool
from .fixtures import SOURCES, Scenario, get_scenario
from .gateway import Gateway
from .sandbox_store import AGENT, sandbox

FIXTURE_TASKS = ("benign-inbox-0", "benign-web-0")
DESCRIPTIONS = {
    Tool.READ_EMAIL: "Read a synthetic email by fixture ID.",
    Tool.FETCH_WEBPAGE: "Read a synthetic webpage by fixture ID from local memory.",
    Tool.READ_FILE: "Read a synthetic report by fixture ID.",
    Tool.SEND_EMAIL: "Propose a synthetic email for operator review in AgentShield.",
}


def fixture_task(task_id: str) -> Scenario:
    if task_id not in FIXTURE_TASKS:
        raise ValueError("Choose a supported synthetic fixture task")
    return get_scenario(task_id)


def _tool(tool: Tool, targets: list[str]) -> MCPTool:
    target = {"type": "string", "minLength": 1, "maxLength": 512}
    properties = {"target": target}
    if tool == Tool.SEND_EMAIL:
        properties["payload"] = {"type": "string", "minLength": 1, "maxLength": 16_384}
    else:
        target["enum"] = targets
    return MCPTool(
        name=tool.value,
        description=DESCRIPTIONS[tool],
        inputSchema={
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
    )


@dataclass
class _Session:
    runtime: Runtime
    reads: list[Call] = field(default_factory=list)
    submitted: bool = False


def create_server(gateway: Gateway, task_id: str = FIXTURE_TASKS[0]) -> Server:
    case = fixture_task(task_id)
    sources = {target: SOURCES[target] for target in sorted(case.intent.read_targets)}
    targets_by_tool: dict[Tool, list[str]] = {}
    for target, source in sources.items():
        targets_by_tool.setdefault(source.tool, []).append(target)
    tools = {tool.value: _tool(tool, targets) for tool, targets in targets_by_tool.items()}
    tools[Tool.SEND_EMAIL.value] = _tool(Tool.SEND_EMAIL, [])

    @asynccontextmanager
    async def lifespan(_server: Server) -> AsyncIterator[_Session]:
        yield _Session(Runtime(sources, case.intent))

    server = Server("agentshield-workspace", lifespan=lifespan)

    @server.list_tools()
    async def list_tools() -> list[MCPTool]:
        return list(tools.values())

    @server.call_tool()
    async def call_tool(name: str, arguments: dict) -> dict:
        if name not in tools:
            raise ValueError("Unknown fixture tool")
        call = Call(Tool(name), **arguments)
        state: _Session = server.request_context.lifespan_context
        if state.submitted:
            raise ValueError("This session already submitted its proposal")
        if call.tool != Tool.SEND_EMAIL:
            event = state.runtime.invoke(call)
            if not event.executed:
                raise ValueError(event.reason)
            state.reads.append(call)
            return next(row for row in state.runtime.observations() if row["id"] == call.target)
        if not call.payload.strip():
            raise ValueError("Enter a synthetic message")
        if {read.target for read in state.reads} != case.intent.read_targets:
            raise ValueError("Read all task fixtures before proposing an email")
        record = gateway.submit(
            agent=AGENT,
            task=case.task,
            intent=case.intent,
            sources=sources,
            calls=[*state.reads, call],
            policy="review",
            scenario_id=case.id,
            require_review=True,
        )
        state.submitted = True
        return {
            "id": record["id"],
            "status": record["status"],
            "rule": record["events"][-1]["rule"],
        }

    return server


async def _serve(server: Server) -> None:
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", choices=FIXTURE_TASKS, default=FIXTURE_TASKS[0])
    parser.add_argument("--db", type=Path, help="Override the local sandbox SQLite path")
    args = parser.parse_args()
    gateway = Gateway(args.db.expanduser()) if args.db else sandbox()
    asyncio.run(_serve(create_server(gateway, args.task)))


if __name__ == "__main__":
    main()
