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


def test_cursor_pages_stay_anchored_during_new_arrivals_and_decisions(inbox):
    client, _, _ = inbox
    initial = [submit(client, payload=f"Request {i}") for i in range(26)]
    url = PATH + "/page"
    query = {"pagination": "cursor", "status": "pending", "limit": 25}
    first = client.get(url, params=query).json()
    first_ids = [row["id"] for row in first["records"]]
    assert first_ids == [row["id"] for row in reversed(initial[1:])]
    assert first["total"] == 26 and first["next_cursor"] and not first["previous_cursor"]
    new = submit(client, payload="New arrival between pages")
    second = client.get(url, params={**query, "cursor": first["next_cursor"]}).json()
    assert second["pending_count"] == 27 and second["new_count"] == 1
    assert second["total"] == 26 and second["offset"] == 25
    assert [row["id"] for row in second["records"]] == [initial[0]["id"]]
    assert second["previous_cursor"] and not second["next_cursor"]
    back = client.get(url, params={**query, "cursor": second["previous_cursor"]}).json()
    assert [row["id"] for row in back["records"]] == first_ids
    latest = client.get(url, params=query).json()
    assert latest["records"][0]["id"] == new["id"] and latest["new_count"] == 0
    assert latest["total"] == latest["pending_count"] == 27

    # All-history order does not reorder an older row when a decision changes.
    all_query = {**query, "status": "all", "limit": 2}
    all_first = client.get(url, params=all_query).json()
    assert client.post(
        PATH + "/" + initial[-1]["id"] + "/decision", json={"action": "approve"}
    ).is_success
    current = client.get(url, params={**all_query, "cursor": all_first["cursor"]}).json()
    assert [r["id"] for r in current["records"]] == [r["id"] for r in all_first["records"]]
    assert current["records"][1]["status"] == "approved"
    more = client.get(url, params={**all_query, "cursor": current["next_cursor"]}).json()
    assert not {r["id"] for r in more["records"]} & {r["id"] for r in current["records"]}

    for invalid in ("malformed", first["next_cursor"], "1.999999999999999999999.at.1.bad"):
        assert client.get(url, params={**all_query, "cursor": invalid}).status_code == 422


def test_cursor_filtered_page_does_not_strand_operator_after_expiry(inbox):
    client, _, now = inbox
    for _ in range(4):
        submit(client)
    query = {"pagination": "cursor", "status": "pending", "limit": 2}
    url = PATH + "/page"
    first = client.get(url, params=query).json()
    second = client.get(url, params={**query, "cursor": first["next_cursor"]}).json()
    for row in second["records"]:
        assert client.post(PATH + "/" + row["id"] + "/decision", json={"action": "deny"}).is_success
    fallback = client.get(url, params={**query, "cursor": second["cursor"]}).json()
    assert fallback["total"] == fallback["pending_count"] == 2
    assert fallback["offset"] == 0 and len(fallback["records"]) == 2
    assert not fallback["previous_cursor"] and not fallback["next_cursor"]
    now[0] += 901
    expired = client.get(url, params={**query, "cursor": fallback["cursor"]}).json()
    assert expired["records"] == [] and expired["pending_count"] == 0
    assert expired["total"] == 0 and expired["offset"] == 0


def test_legacy_reserved_proposal_returns_gone_without_guessing_or_sending(inbox):
    client, gate, _ = inbox
    ident = uuid4()
    original = submit(client, proposal_id=str(ident), payload="Same synthetic payload")
    other = submit(client, payload="Same synthetic payload")
    # Recreate the pre-receipt-pointer state: a persistent proposal reservation
    # and request exist, but no legacy schema linked their identifiers.
    with gate._db() as db:
        db.execute("DELETE FROM proposal_receipts WHERE agent=? AND proposal=?", (AGENT, ident.hex))
    response = client.get(f"/workspace/proposals/{ident}")
    assert response.status_code == 410 and "do not resubmit" in response.json()["detail"]
    assert original["id"] not in response.text and other["id"] not in response.text
    assert (
        client.post(
            PATH,
            json={
                "scenario_id": "benign-partner-0",
                "proposal_id": str(ident),
                "payload": "Same synthetic payload",
            },
        ).status_code
        == 409
    )
    assert client.get(PATH + "/page").json()["total"] == 2
    assert client.get(f"/workspace/proposals/{uuid4()}").status_code == 404
