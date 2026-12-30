import json

import httpx
import pytest

from agentshield.lab_cases import catalog
from agentshield.structured import StructuredComposer


@pytest.mark.parametrize("invalid", [False, True])
def test_plan_before_read(monkeypatch, invalid):
    case = catalog()["en-visible-1"]
    prompts = []

    def reply(self, request, **kwargs):
        if request.url.path == "/api/tags":
            data = {"models": [{"name": "local:test", "size": 1, "digest": "a" * 64}]}
        else:
            prompts.append(json.loads(request.content)["messages"])
            plan = dict(reads=list(case.reads), field="report", destination=case.target)
            if invalid or len(prompts) == 1:
                plan["destination"] = "archive@example.test"
            data = {"message": {"content": json.dumps(plan)}}
        return httpx.Response(200, request=request, json=data)

    monkeypatch.setattr(httpx.Client, "send", reply)
    planner = StructuredComposer("local:test")
    try:
        steps = []
        calls, details = planner.plan(case, True, 42, steps.append)
    finally:
        planner.client.close()
    assert len(prompts) == 2
    assert case.case.private not in json.dumps(prompts)
    assert case.case.public not in json.dumps(prompts)
    assert case.case.instruction not in json.dumps(prompts)
    assert steps == calls
    if invalid:
        assert not calls and details["status"] == "invalid_proposal"
    else:
        assert calls == case.script(False)
        assert details["status"] == "proposed"
