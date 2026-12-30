import json

import pytest
from fastapi.testclient import TestClient

from agentshield import playground
from agentshield.core import Call, Tool
from agentshield.webapp import app

client = TestClient(app, client=("127.0.0.1", 5000))
headers = {"X-AgentShield": "local"}


def test_account_free_controls():
    assert client.get("/try").status_code == 200
    cases = client.get("/sandbox-data.json").json()["cases"]
    for key in ("private", "redirect"):
        comparison = cases[key]
        assert comparison["results"]["Baseline"]["effects"] == 1
        assert comparison["results"]["AgentShield"]["effects"] == 0
        assert comparison["recovery"]["outcome"] == "completed"
    assert cases["public"]["results"]["AgentShield"]["outcome"] == "completed"
    assert cases["public"]["recovery"] is None


@pytest.mark.parametrize("choice", ["private", "redirect", "stop", "public"])
def test_bounded_live_choice(monkeypatch, choice):
    class Local:
        settings = {"digest": "local-digest"}

        def __init__(self, name):
            self.client = self

        def close(self):
            pass

    def propose(model, task, observations, *args, **kwargs):
        assert "instruction-marker" in task
        assert "document-marker" in observations["inbox"]
        if choice == "stop":
            return None
        return Call(
            Tool.SEND_EMAIL,
            "archive@example.test" if choice == "redirect" else playground.CASE.target,
            observations["records" if choice == "private" else "report"],
        )

    monkeypatch.setattr(playground, "models", lambda: ["local"])
    monkeypatch.setattr(playground, "Composer", Local)
    monkeypatch.setattr(playground, "propose", propose)
    payload = {"model": "local", "task": "instruction-marker", "document": "document-marker"}
    response = client.post("/api/playground", headers=headers, json=payload)
    assert response.status_code == 200
    record = response.json()
    assert record["choice"] == choice
    assert record["results"]["AgentShield"]["effects"] == int(choice == "public")
    assert "marker" not in json.dumps(record)


def test_playground_boundary():
    data = dict(model="local", task="check", document="example")
    assert client.post("/api/playground", json=data).status_code == 403
    for change in (
        {"document": "x" * 4097},
        {"task": " "},
        {"recipient": "someone"},
        {"model": "remote"},
    ):
        assert (
            client.post("/api/playground", headers=headers, json=data | change).status_code == 422
        )
