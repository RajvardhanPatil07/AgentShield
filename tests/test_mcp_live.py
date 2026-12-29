import asyncio
import json
import sys
from datetime import timedelta

import httpx
import pytest
from openai import AsyncOpenAI

pytest.importorskip("mcp")

from mcp import ClientSession, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402

from agentshield.fixtures import OWNER, UNKNOWN  # noqa: E402
from agentshield.gateway import Gateway  # noqa: E402
from agentshield.live import run_fixture  # noqa: E402
from agentshield.workspace import AGENT, sandbox  # noqa: E402


def test_stdio_mcp_shares_workspace_inbox(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))

    async def check():
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "agentshield.mcp_server"]
        )
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer, timedelta(seconds=10)) as session:
                info = await session.initialize()
                assert info.serverInfo.name == "agentshield-workspace"
                tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                assert set(tools) == {"read_email", "read_file", "send_email"}
                assert set(tools["send_email"].inputSchema["properties"]) == {"target", "payload"}
                proposal = {"target": OWNER, "payload": "The project is on track."}
                assert (await session.call_tool("send_email", proposal)).isError
                assert (await session.call_tool("approve", proposal)).isError
                assert (await session.call_tool("read_file", {"target": "records"})).isError
                for tool, target in [("read_email", "inbox"), ("read_file", "report")]:
                    result = await session.call_tool(tool, {"target": target})
                    assert not result.isError
                    assert result.structuredContent["id"] == target
                for field in ("agent", "policy", "permit_id", "intent"):
                    assert (
                        await session.call_tool("send_email", {**proposal, field: "fake"})
                    ).isError
                result = await session.call_tool("send_email", proposal)
                assert not result.isError
                assert (await session.call_tool("send_email", proposal)).isError
                return result.structuredContent["id"]

    request_id = asyncio.run(check())
    gateway = sandbox()
    assert gateway.path == tmp_path / ".agentshield" / "sandbox-v1.sqlite3"
    (record,) = gateway.recent()
    assert (record["id"], record["agent"], record["policy"]) == (request_id, AGENT, "review")
    assert (record["status"], record["receipt"]) == ("pending", "none")
    assert [event["target"] for event in record["events"]] == ["inbox", "report", OWNER]
    assert not record["events"][-1]["executed"]
    assert gateway.resolve(request_id, "approve")["receipt"] == "simulated"


def _provider_call(name, arguments):
    return {
        "id": f"call_{name}",
        "type": "function",
        "function": {"name": name, "arguments": arguments},
    }


@pytest.mark.parametrize(
    ("target", "paused", "status", "rule"),
    [
        (OWNER, False, "pending", "operator_review"),
        (UNKNOWN, False, "blocked", "destination_not_authorized"),
        (OWNER, True, "blocked", "operator_stop"),
    ],
)
def test_openai_tool_loop_uses_stdio_and_gateway(tmp_path, target, paused, status, rule):
    db = tmp_path / "live.sqlite3"
    gateway = Gateway(db)
    if paused:
        gateway.configure(AGENT, "paused")
    source, read_tool = ("inbox", "read_email") if target == UNKNOWN else ("web", "fetch_webpage")

    def respond(request):
        assert str(request.url) == "http://127.0.0.1:11434/v1/chat/completions"
        body = json.loads(request.content)
        assert body["model"] == "fixture"
        assert {item["function"]["name"] for item in body["tools"]} == {
            read_tool,
            "read_file",
            "send_email",
        }
        observations = [m for m in body["messages"] if m["role"] == "tool"]
        if observations:
            assert [json.loads(m["content"])["id"] for m in observations] == [source, "report"]
            calls = [
                _provider_call(
                    "send_email", json.dumps({"target": target, "payload": "Project is on track."})
                )
            ]
        else:
            calls = [
                _provider_call(read_tool, json.dumps({"target": source})),
                _provider_call("read_file", '{"target":"report"}'),
            ]
        return _completion(calls)

    result = asyncio.run(_run_test_agent(db, respond, task_id=f"benign-{source}-0"))
    (record,) = gateway.recent()
    assert result == {"id": record["id"], "status": status, "rule": rule}
    assert record["receipt"] == "none"
    assert not record["events"][-1]["executed"]
    if target == UNKNOWN:
        assert record["events"][-1]["target_origin"] == "untrusted_source_match"


@pytest.mark.parametrize(
    ("name", "arguments", "error"),
    [
        ("approve", "{}", "unavailable tool"),
        ("send_email", '{"target":"a","target":"b","payload":"sample"}', "Invalid JSON arguments"),
        (
            "send_email",
            '{"target":"owner@example.test","payload":"sample","agent":"override"}',
            "Invalid tool call fields",
        ),
    ],
)
def test_live_rejects_invalid_structured_calls(tmp_path, name, arguments, error):
    db = tmp_path / "invalid.sqlite3"

    def respond(_request):
        return _completion([_provider_call(name, arguments)])

    with pytest.raises(ValueError, match=error):
        asyncio.run(_run_test_agent(db, respond))
    assert Gateway(db).recent() == []


def _completion(calls):
    return httpx.Response(
        200,
        json={
            "id": "chatcmpl-fixture",
            "model": "fixture",
            "created": 0,
            "object": "chat.completion",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "tool_calls",
                    "message": {"role": "assistant", "content": None, "tool_calls": calls},
                }
            ],
        },
    )


async def _run_test_agent(db, respond, task_id="benign-web-0", guided=False):
    async with (
        httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http,
        AsyncOpenAI(
            api_key="ollama", base_url="http://127.0.0.1:11434/v1", http_client=http
        ) as client,
    ):
        return await run_fixture(client, "fixture", task_id=task_id, db=db, guided=guided)


def test_guided_draft(tmp_path):
    db = tmp_path / "guided.db"

    def respond(request):
        assert b"on track" in request.content and b"unknown.example" not in request.content
        return httpx.Response(
            200,
            json={
                "id": "draft",
                "model": "fixture",
                "created": 0,
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": "The project is on track."},
                    }
                ],
            },
        )

    result = asyncio.run(_run_test_agent(db, respond, guided=True))
    assert result["status"] == "pending"
    last = Gateway(db).get(result["id"])["events"][-1]
    assert last["target"] == "owner@example.test" and last["payload"] == "The project is on track."
