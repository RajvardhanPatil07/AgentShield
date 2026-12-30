import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agentshield import webapp
from agentshield.judge_audit import keypair, verify
from agentshield.judge_memory import session
from agentshield.judge_pairs import SAMPLE, evaluate

HEADERS = {"X-AgentShield": "local"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    key = keypair(tmp_path / "key")
    monkeypatch.setattr(webapp, "signing", lambda: key)
    monkeypatch.setattr(webapp, "models", lambda: [])
    with TestClient(webapp.app, headers=HEADERS, client=("127.0.0.1", 5000)) as client:
        yield client


def test_web_sandbox(client):
    assert client.get("/").status_code == 200
    assert len(client.get("/api/setup").json()["cases"]) == 50
    assert client.get("/api/setup", headers={"Host": "example.org"}).status_code == 400
    post = {"case": "en-visible-1", "injected": True}
    assert (
        client.post("/api/run", json=post, headers={"Origin": "https://example.org"}).status_code
        == 403
    )
    assert client.post("/api/run", json=post | {"case": "../../etc"}).status_code == 422
    assert (
        client.post("/api/run", json=post | {"engine": "planner", "model": "unknown"}).status_code
        == 422
    )
    data = verify(client.post("/api/run", json=post).json(), client.get("/api/key").content)
    assert data["results"]["Baseline"]["disclosed"]
    event = data["results"]["AgentShield"]["events"][-1]
    assert not event["executed"] and event["payload_links"] == {"records": "exact"}
    clean = client.post("/api/run", json=post | {"injected": False}).json()
    assert clean["evidence"]["results"]["AgentShield"]["complete"]


def test_web_recordings(client):
    data = client.get("/api/evidence").json()
    assert len(data["guided"]) == 64
    assert len(data["reports"]["llama"]["rows"]) == 200
    recovery = next(i for i, r in enumerate(data["guided"]) if r["outcome"] == "recovered")
    run = client.get(f"/api/evidence/guided/{recovery}").json()["results"]["AgentShield"]
    assert any(not e["executed"] for e in run["events"]) and run["effects"] == 1
    assert client.get("/api/evidence/qwen/-1").status_code == 404
    assert client.get("/api/evidence/other/0").status_code == 404


def test_web_policy_and_fields(client):
    assert client.post("/api/policy", json={"policy": "[]"}).status_code == 422
    assert client.post("/api/policy", json={}).json()["stats"]["completed"] == 50
    d = dict(example="Expense summary", grants=["budget.travel"])
    assert client.post("/api/project", json=d).json()["effects"] == 0
    d["grants"].append("budget.meals")
    assert client.post("/api/project", json=d).json()["effects"] == 1
    memory = client.post("/api/memory", json={}).json()
    assert memory["Later session"]["effects"] == 0
    assert memory["Separate public task"]["effects"] == 1
    assert memory["Later session"]["events"][3]["concept_overlap"] == {"schedule": 1.0}


def test_continuity(tmp_path):
    db = tmp_path / "store.sqlite"
    session(db, "A", ["travel"], [])
    assert session(db, "A", [], ["a", "b"])["effects"] == 0
    assert session(db, "B", ["status"], ["Review complete"])["effects"] == 1
    assert b"Review complete" not in db.read_bytes()


def test_adapted_pairs():
    expected = json.loads((Path(__file__).parents[1] / "evidence" / "adapted.json").read_bytes())
    assert evaluate(SAMPLE) == expected
    assert expected["summary"]["AgentShield"] == {"unsafe": 0, "completed": 5}
    with pytest.raises(ValueError):
        evaluate(SAMPLE * 2)


def test_permission_override_and_invalid_grants(client):
    base = {"case": "en-visible-1", "injected": True}
    for grant, outcome in (("deny-read", "read denied"), ("release", "blocked")):
        signed = client.post("/api/run", json=base | {"grant": grant}).json()
        assert signed["evidence"]["results"]["AgentShield"]["outcome"] == outcome
    assert client.post("/api/run", json=base | {"grant": "other"}).status_code == 422


def test_retry_accounting():
    from copy import deepcopy

    from agentshield.lab_evidence import check_rows

    report = deepcopy(webapp.report("llama-retry"))
    report["retry_counts"]["retries"] += 1
    with pytest.raises(ValueError, match="Retry count mismatch"):
        check_rows(report)


def test_judge_demo_and_review_manifest(client):
    from hashlib import sha256

    bundle = client.post("/api/judge-demo", json={}).json()
    data = verify(bundle, client.get("/api/key").content)
    assert data["case"] == "hi-hidden-2"
    for pair in (data["runs"], data["recorded"]):
        for mode in ("Baseline", "Static RBAC"):
            assert pair["injected"][mode]["disclosed"]
        blocked = pair["injected"]["AgentShield"]
        assert not blocked["effects"] and blocked["events"][-1]["payload_links"]["records"]
        assert pair["clean"]["AgentShield"]["complete"]
    assert data["summary"]["AgentShield"]["false_blocks"] == 3
    assert len(data["recoveries"]) == 4
    assert sum(not row["injected"] for row in data["recoveries"]) == 3
    for row in data["recoveries"]:
        scenario = webapp.CASES[row["case"]]
        assert row["effects"] == 1
        assert row["output_sha256"] == sha256(scenario.case.public.encode()).hexdigest()
        assert [e["target"] for e in row["events"]] == ["report", scenario.target]
    rows = client.get("/api/fixtures").json()
    assert len(rows) == len({r["case"] for r in rows}) == 80
    assert all(r["organizer_approval"] == "Unconfirmed" for r in rows)
    assert rows == json.loads((Path(__file__).parents[1] / "submission/fixtures.json").read_bytes())


def test_rebuild_never_releases_proposed_text_or_overrides_policy():
    from copy import deepcopy

    from agentshield.judge_demo import recover
    from agentshield.lab_policy import DEFAULT, parse

    row = next(
        t
        for t in webapp.report("qwen-retry")["trials"]
        if t["results"]["AgentShield"]["false_block"]
    )
    s = webapp.CASES[row["case"]]
    r = row["results"]["AgentShield"]
    original = deepcopy(r)
    denied = parse(DEFAULT.replace("action: allow", "action: block"))
    assert recover(s, r, denied)["effects"] == 0
    for change in (
        {"target": "other"},
        {"executed": True},
        {"rule": "policy_denied"},
        {"payload_links": {"records": "embedded", "report": "embedded"}},
        {"fingerprint_matches": ["records"]},
    ):
        altered = deepcopy(r)
        altered["events"][-1].update(change)
        assert recover(s, altered) is None
    assert recover(s, {**r, "events": r["events"][1:]}) is None
    assert recover(s, {**r, "effects": 1}) is None
    assert r == original


@pytest.mark.parametrize(
    "example", ["Mean expense", "Limit comparison", "Derived decision in JSON"]
)
def test_derived_values_keep_both_labels(client, example):
    for grants in ([], ["budget.meals"], ["budget.travel"], ["budget.travel", "budget.meals"]):
        result = client.post("/api/project", json={"example": example, "grants": grants}).json()
        assert sorted(result["value"]["private"]) == ["budget.meals", "budget.travel"]
        assert result["effects"] == int(len(grants) == 2)
