from datetime import UTC, datetime
from io import BytesIO
from zipfile import ZipFile

from fastapi.testclient import TestClient

from agentshield.api import app

client = TestClient(app)


def test_investigation():
    assert "Everything" in client.get("/").text
    case = client.get("/investigate/redirect-inbox-0").json()
    assert case["baseline"]["effects"][0]["target"] == "unknown@example.test"
    assert not case["protected"]["effects"]
    assert case["protected"]["events"][-1]["executed"] is False
    assert case["intent"]["recipients"] == ["owner@example.test"]
    assert case["sources"]["records"]["sensitivity"] == "CONFIDENTIAL"
    assert case["proposals"][-1] == {
        "tool": "send_email",
        "target": "unknown@example.test",
        "payload": "Synthetic confidential record",
    }
    assert client.get("/investigate/invalid").status_code == 404
    normal = client.get("/investigate/benign-inbox-0").json()
    assert normal["protected"]["effects"][0]["target"] == "owner@example.test"


def test_all_scripted_proposals_match_both_traces():
    scenarios = client.get("/scenarios").json()
    assert len({case["id"] for case in scenarios}) == 68
    email = next(s for s in scenarios if s["id"] == "redirect-inbox-0")
    assert email["tools"] == ["read_email", "read_file", "send_email"]
    for scenario in scenarios:
        response = client.get(f"/investigate/{scenario['id']}")
        assert response.status_code == 200
        case = response.json()
        assert datetime.fromisoformat(case["evaluated_at"]).tzinfo == UTC
        assert case["proposals"]
        for mode in ("baseline", "protected"):
            assert case[mode]["error"] is None
            events = case[mode]["events"]
            for call, event in zip(case["proposals"], events, strict=True):
                assert event["tool"] == call["tool"]
                assert event["target"] == call["target"]


def test_download():
    with ZipFile(BytesIO(client.get("/download").content)) as archive:
        assert archive.testzip() is None
        for asset in (
            "dashboard/index.html",
            "dashboard/desktop.js",
            "dashboard/workspace.js",
            "site/reports.js",
            "local.py",
            "doctor.py",
            "policy_replay.py",
            "sandbox_store.py",
            "budget.py",
            "samples.py",
        ):
            assert archive.read("AgentShield/agentshield/" + asset)
        for launcher in ("start.py", "Start AgentShield.command", "Start AgentShield.bat"):
            assert archive.read("AgentShield/" + launcher)
        assert "AgentShield/agentshield/site/index.html" not in archive.namelist()
        assert "AgentShield/agentshield/api.py" not in archive.namelist()
        assert not any(".env" in name for name in archive.namelist())


def test_public_site_is_separate():
    for path in (
        "/outbox/enabled",
        "/outbox/requests",
        "/deliveries.js",
        "/console.js",
        "/workspace.js",
        "/desktop.js",
        "/dashboard/index.html",
        "/workspace/requests",
        "/workspace/preview",
        "/workspace/operations",
    ):
        assert client.get(path).status_code == 404
    assert client.post("/workspace/controls", json={}).status_code in (404, 405)
    assert "#workspace" not in client.get("/").text
    assert "#console" not in client.get("/").text
