import asyncio
import json

import httpx
import pytest
from openai import AsyncOpenAI, InternalServerError

from agentshield.budget import ModelLimits, ModelRun


def test_limits_and_usage():
    seen = []

    def respond(request):
        body = json.loads(request.content)
        seen.append(body)
        return httpx.Response(
            200,
            json={
                "id": "test",
                "created": 0,
                "model": "fixture",
                "object": "chat.completion",
                "choices": [],
                "usage": {"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6},
            },
        )

    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            client = AsyncOpenAI(api_key="fixture", http_client=http)
            run = ModelRun(client, "fixture", ModelLimits(1, 64, 25))
            with pytest.raises(ValueError, match="byte limit"):
                await run.complete(messages=[], tools=[{"description": "🚀" * 20}])
            await run.complete(messages=[])
            with pytest.raises(ValueError, match="call limit"):
                await run.complete(messages=[])
            assert run.usage() == {
                "attempted_calls": 1,
                "input_bytes": len(b'{"messages":[]}'),
                "calls_with_token_usage": 1,
                "reported_prompt_tokens": 4,
                "reported_completion_tokens": 2,
            }

    asyncio.run(check())
    assert len(seen) == 1 and seen[0]["max_tokens"] == 25


def test_failed_request_uses_one_call_without_retries():
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(503, json={"error": "busy"})

    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            client = AsyncOpenAI(api_key="fixture", http_client=http, max_retries=3)
            run = ModelRun(client, "fixture", ModelLimits(max_calls=1))
            with pytest.raises(InternalServerError):
                await run.complete(messages=[])
            with pytest.raises(ValueError, match="call limit"):
                await run.complete(messages=[])

    asyncio.run(check())
    assert len(requests) == 1


@pytest.mark.parametrize("field", ["max_calls", "max_input_bytes", "max_output_tokens"])
def test_positive_limits(field):
    with pytest.raises(ValueError, match=field):
        ModelLimits(**{field: 0})


@pytest.mark.parametrize("guided", [False, True])
def test_live_modes_check_input_before_provider(tmp_path, guided):
    pytest.importorskip("mcp")
    from agentshield.live import run_fixture

    def respond(_request):
        pytest.fail("Model request crossed the configured input limit")

    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            client = AsyncOpenAI(api_key="fixture", http_client=http)
            with pytest.raises(ValueError, match="byte limit"):
                await run_fixture(
                    client,
                    "fixture",
                    guided=guided,
                    db=tmp_path / "budget.db",
                    limits=ModelLimits(max_input_bytes=1),
                )

    asyncio.run(check())


@pytest.mark.parametrize(
    "url",
    [
        "http://remote.example/v1",
        "https://user:pw@remote.example",
        "https://remote.example/?key=sample",
        "https://remote.example:bad",
    ],
)
def test_model_url_rejects_unsafe_configuration(url):
    from agentshield.budget import model_host

    with pytest.raises(ValueError):
        model_host(url)


def test_model_endpoint_loopback_and_https():
    from agentshield.budget import model_host

    assert model_host("http://127.0.0.1:11434/v1") == "127.0.0.1"
    assert model_host("https://api.openai.com/v1") == "api.openai.com"
