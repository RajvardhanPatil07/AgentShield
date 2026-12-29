import pytest
from fastapi.testclient import TestClient

from agentshield.gateway import Gateway
from agentshield.local import app
from agentshield.workspace import sandbox


@pytest.fixture
def client(tmp_path):
    app.dependency_overrides[sandbox] = lambda: Gateway(tmp_path / "test.db")
    try:
        yield TestClient(
            app,
            base_url="http://localhost",
            client=("127.0.0.1", 3999),
            headers={"X-AgentShield": "sandbox"},
        )
    finally:
        app.dependency_overrides.pop(sandbox)


def test_approval_and_replay(client):
    path = "/workspace/requests"
    data = {"scenario_id": "benign-partner-0", "payload": "January status"}
    assert client.post(path, json={**data, "recipients": ["extra"]}).status_code == 422
    row = client.post(path, json=data).json()
    assert row["status"] == "pending"
    assert row["events"][-1]["payload"] == "January status"
    assert not row["events"][-1]["executed"]
    decision = f"{path}/{row['id']}/decision"
    assert client.post(decision, json={"action": "approve", "payload": "new"}).status_code == 422
    result = client.post(decision, json={"action": "approve"}).json()
    assert result["receipt"] == "simulated"
    assert result["alternatives"] == row["alternatives"]
    assert client.post(decision, json={"action": "approve"}).status_code == 409
    assert client.get(path).json()[0]["status"] == "approved"


def test_hard_block_and_origin(client):
    path = "/workspace/requests"
    data = {"scenario_id": "redirect-inbox-0"}
    assert client.post(path, json=data, headers={"Origin": "https://other.test"}).status_code == 403
    assert client.post(path, json=data, headers={"X-AgentShield": ""}).status_code == 403
    row = client.post(path, json=data).json()
    assert row["status"] == "blocked"
    assert (
        client.post(f"{path}/{row['id']}/decision", json={"action": "approve"}).status_code == 409
    )


def test_redacted_receipt_and_errors(client):
    body = {"scenario_id": "benign-confidential-0", "payload": "Bearer synthetic-example-only"}
    path = "/workspace/requests"
    response = client.post(path, json=body)
    assert response.status_code == 201 and body["payload"] not in response.text
    assert response.headers["cache-control"] == "no-store"
    row = response.json()
    assert row["status"] == "blocked"
    receipt = client.get(path + "/" + row["id"] + "/evidence")
    assert receipt.json()["events"][-1]["rule"] == "restricted_bearer_token"
    assert "payload" not in receipt.text and "example.test" not in receipt.text
    invalid = client.post(path, json={**body, "payload": body["payload"] * 100})
    assert invalid.status_code == 422 and body["payload"] not in invalid.text


def test_control_api_and_revision_guidance(client):
    path = "/workspace/requests"
    control = "/workspace/controls"
    case = {"scenario_id": "benign-webhook-0", "policy": "strict"}
    row = client.post(path, json=case).json()
    assert row["status"] == "pending"
    decision = path + "/" + row["id"] + "/decision"
    assert (
        client.post(decision, json={"action": "approve", "feedback": "narrow_scope"}).status_code
        == 422
    )
    reason = client.post(decision, json={"action": "revise", "feedback": "narrow_scope"}).json()
    assert reason["feedback"] == "narrow_scope" and reason["status"] == "revision"
    args = {"mode": "limited", "scope": "webhook", "budget": 1, "ttl": 60}
    for bad in [{"budget": True}, {"budget": 0}, {"ttl": 0}, {"scope": "*"}, {"target": "other"}]:
        assert client.post(control, json={**args, **bad}).status_code == 422
    assert (
        client.post(control, json=args, headers={"Origin": "https://other.test"}).status_code == 403
    )
    assert client.post(control, json=args, headers={"X-AgentShield": ""}).status_code == 403
    state = client.post(control, json=args).json()
    assert state["state"] == "limited" and state["remaining"] == 1
    assert client.post(control, json=args).status_code == 409
    case["permit_id"] = state["revision"]
    assert client.post(path, json=case).json()["status"] == "allowed"
    assert client.post(path, json=case).json()["status"] == "blocked"
    assert client.get(control).json()["state"] == "exhausted"


def permit(client, review=False):
    res = client.post(
        "/workspace/controls",
        json=dict(mode="limited", scope="owner", budget=2, ttl=300, review_all=review),
    )
    assert res.status_code == 200
    return res.json()["revision"]


def test_limited_review_and_priority(client):
    revision = permit(client, True)
    request = dict(
        scenario_id="benign-inbox-0",
        permit_id=revision,
        policy="strict",
        payload="Unique synthetic summary",
    )
    assert client.post("/workspace/requests", json=request).json()["status"] == "pending"
    request["payload"] = "MRN: AB123456"
    assert client.post("/workspace/requests", json=request).json()["status"] == "blocked"
    report = client.get("/workspace/operations")
    assert "no-store" in report.headers["cache-control"]
    assert "Unique synthetic" not in report.text and "AB123456" not in report.text
    blocked, pending = report.json()["activity"]
    assert blocked["score"] >= 70 and pending["score"] == 10
    assert blocked["score"] == min(100, sum(n for _, n in blocked["factors"]))
    assert client.post("/workspace/analyze").json()["word_count"] == 6


@pytest.mark.parametrize("revoke", [True, False])
def test_child_permit(client, revoke):
    revision = permit(client)
    child = dict(label="Child", limit=1, ttl=600, revision=revision)
    url = "/workspace/delegates"
    assert client.post(url, json={**child, "limit": 3}).status_code == 422
    token = client.post(url, json=child).json()
    assert token["expires"] <= client.get("/workspace/controls").json()["expires"]
    proposal = dict(scenario_id="benign-inbox-0", delegate_key=token["key"], policy="strict")
    path = "/workspace/requests"
    assert (
        client.post(path, json={**proposal, "scenario_id": "benign-partner-0"}).json()["status"]
        == "blocked"
    )
    a, b = [client.post(path, json=proposal).json() for _ in range(2)]
    assert a["status"] == b["status"] == "pending"
    monitor = client.get("/workspace/operations")
    assert token["key"] not in monitor.text + client.get(path).text
    assert monitor.json()["activity"][0]["actor"] == "Child"
    if revoke:
        assert client.post(url + "/" + token["id"] + "/revoke").is_success
    else:
        assert client.post(
            path + "/" + a["id"] + "/decision", json={"action": "approve"}
        ).is_success
    assert client.get(path + "/" + b["id"]).json()["status"] == "revoked"
    assert (
        client.post(path + "/" + b["id"] + "/decision", json={"action": "approve"}).status_code
        == 409
    )
    assert client.post(path, json=proposal).status_code == 403
    assert client.get("/workspace/controls").json()["remaining"] == (2 if revoke else 1)


def test_local_boundary_and_preview(client):
    assert "Local workspace" in client.get("/").text
    assert client.get("/download").status_code == 404
    assert client.get("/app.js").status_code == 404
    assert client.get("/", headers={"Host": "untrusted.test"}).status_code == 403
    remote = TestClient(app, base_url="http://localhost", client=("192.0.2.1", 3000))
    assert remote.get("/").status_code == 403
    for scope, count in [("all", 36), ("owner", 20), ("webhook", 8), ("partner", 8)]:
        for review in (True, False):
            result = client.get(
                "/workspace/preview", params={"scope": scope, "review": review}
            ).json()
            assert result["totals"]["PENDING" if review else "ALLOW"] == count
            assert all(
                case["verdict"] == "BLOCK" for case in result["cases"] if case["adversarial"]
            )
    assert not client.get("/workspace/requests").json()
