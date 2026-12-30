"""Regression tests for the local review queue and lost POST acknowledgements."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from agentshield.fixtures import SOURCES, get_scenario
from agentshield.gateway import Gateway
from agentshield.local import app
from agentshield.workspace import AGENT, sandbox

PATH = "/workspace/requests"


@pytest.fixture
def inbox(tmp_path):
    now = [1000.0]
    gate = Gateway(tmp_path / "inbox.db", clock=lambda: now[0])
    app.dependency_overrides[sandbox] = lambda: gate
    try:
        yield (
            TestClient(
                app,
                base_url="http://localhost",
                client=("127.0.0.1", 3999),
                headers={"X-AgentShield": "sandbox"},
            ),
            gate,
            now,
        )
    finally:
        app.dependency_overrides.pop(sandbox)


def submit(client, **kwargs):
    result = client.post(PATH, json={"scenario_id": "benign-partner-0", **kwargs})
    assert result.status_code == 201, result.text
    return result.json()


def test_pending_count_and_paging_reach_oldest_request(inbox):
    client, _, now = inbox
    controls = client.get("/workspace/controls").json()
    rows = [submit(client, payload=f"Synthetic sample {i}") for i in range(105)]
    assert client.get("/workspace/controls").json() == controls
    assert len(client.get(PATH).json()) == 100  # preserve legacy route and its contract
    page = client.get(PATH + "/page", params={"limit": 25, "status": "pending"}).json()
    assert page["pending_count"] == page["total"] == 105
    assert len(page["records"]) == 25
    all_ids = []
    for offset in range(0, 105, 25):
        result = client.get(PATH + "/page", params={"offset": offset, "status": "pending"}).json()
        all_ids.extend(r["id"] for r in result["records"])
    assert all_ids == [r["id"] for r in reversed(rows)]
    assert client.get(PATH + "/" + rows[0]["id"]).json()["status"] == "pending"

    client.post(PATH + "/" + rows[0]["id"] + "/decision", json={"action": "approve"})
    approved = client.get(PATH + "/page", params={"status": "approved"}).json()
    assert approved["pending_count"] == 104 and approved["total"] == 1
    assert approved["records"][0]["id"] == rows[0]["id"]
    now[0] += 901
    expired = client.get(PATH + "/page", params={"status": "pending", "offset": 100}).json()
    assert expired["pending_count"] == expired["total"] == expired["offset"] == 0


def test_search_metadata_and_proposal_receipt_scope(inbox):
    client, gate, _ = inbox
    proposal_id = uuid4()
    body = {"proposal_id": str(proposal_id), "payload": "Unique non-searchable sample"}
    original = submit(client, **body)
    duplicate = client.post(PATH, json={"scenario_id": "benign-partner-0", **body})
    assert duplicate.status_code == 409
    recovery = f"/workspace/proposals/{proposal_id}"
    assert client.get(recovery).json()["id"] == original["id"]
    assert client.get(f"/workspace/proposals/{uuid4()}").status_code == 404
    assert client.get(PATH + "/page", params={"q": "workspace assistant"}).json()["total"] == 1
    assert client.get(PATH + "/page", params={"q": "non-searchable"}).json()["total"] == 0
    assert client.get(PATH + "/page", params={"q": original["id"]}).json()["total"] == 1

    case = get_scenario("benign-partner-0")
    other = gate.submit(
        agent="Separate agent",
        task=case.task,
        intent=case.intent,
        sources=SOURCES,
        calls=case.calls,
        proposal_id=proposal_id,
    )
    assert gate.proposal_receipt(AGENT, proposal_id)["id"] == original["id"]
    assert gate.proposal_receipt("Separate agent", proposal_id)["id"] == other["id"]
    assert client.get(recovery).json()["id"] == original["id"]
    assert client.get(PATH + "/page", params={"q": "separate agent"}).json()["total"] == 1
    client.post(PATH + "/" + original["id"] + "/decision", json={"action": "approve"})
    assert client.get(recovery).json()["status"] == "approved"
    assert client.get(PATH + "/page").json()["total"] == 2


def test_lost_response_does_not_consume_another_send(inbox):
    client, _, _ = inbox
    revision = client.post(
        "/workspace/controls", json={"mode": "limited", "scope": "partner", "budget": 2, "ttl": 300}
    ).json()["revision"]
    ident = str(uuid4())
    body = {
        "scenario_id": "benign-partner-0",
        "permit_id": revision,
        "policy": "strict",
        "proposal_id": ident,
        "payload": "Synthetic update",
    }
    # The first response is deliberately discarded as if the connection dropped.
    assert client.post(PATH, json=body).status_code == 201
    assert client.post(PATH, json=body).status_code == 409
    assert client.get(f"/workspace/proposals/{ident}").json()["receipt"] == "simulated"
    assert client.get("/workspace/controls").json()["remaining"] == 1
    assert client.get(PATH + "/page").json()["total"] == 1
