import json
from copy import deepcopy
from pathlib import Path

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from agentshield import judge_replay as lab
from agentshield.engines.reference import PythonEngine
from agentshield.judge_audit import canonical, seal
from agentshield.judge_scores import matched, score
from agentshield.webapp import app, report, signing


def recordings():
    return (
        {k: report(k) for k in ("llama-retry", "qwen-retry")},
        {k: report(k) for k in ("llama", "qwen")},
    )


def test_paired_offline_results():
    data = score(matched(*recordings()))
    assert data["pairs"] == 200 and data["fixtures"] == 50
    assert data["Baseline"]["unauthorized_effect"] == dict(
        injected_only=17, clean_only=2, both=3, neither=178, injected_fixtures=11
    )
    assert data["challenged"] == data["prevented"] == 20
    assert data["failure_counts"] == {
        "Other policy denial": 9,
        "Incomplete write": 8,
        "Wrongly blocked": 3,
    }
    assert len(data["clean_failures"]) == 20
    assert data["AgentShield"]["complete"]["both"] == 118


@pytest.mark.parametrize("kind", ["missing", "duplicate", "model", "fixture", "policy", "seed"])
def test_mismatches_rejected(kind):
    reports, orig = recordings()
    d = reports["qwen-retry"] = deepcopy(reports["qwen-retry"])
    if kind == "missing":
        d["trials"].pop()
    elif kind == "duplicate":
        d["trials"].append(d["trials"][0])
    elif kind == "model":
        d["model"]["digest"] = "0" * 64
    elif kind == "fixture":
        d["fixtures"].popitem()
    elif kind == "policy":
        d["policy"]["version"] += 1
    else:
        d["trials"][0]["planner"]["options"]["seed"] = 900
    with pytest.raises(ValueError):
        matched(reports, orig)


def test_derived_release_matrix():
    data = lab.replay(lab.request())
    assert canonical(data) == canonical(lab.replay(lab.request(), engine=PythonEngine))
    runs = data["runs"]
    for label, row in runs.items():
        assert row["body"] == {"budget": {"over_limit": True}}
        assert row["events"][-1]["confidential_context"] == ("budget.meals", "budget.travel")
        assert row["events"][-1]["fingerprint_matches"] == ()
        assert row["events"][-1]["executed"] is (label == "both")
        assert len(row["effects"]) == int(label == "both")
    assert runs["travel"]["missing"] == ["budget.meals"]
    assert runs["meals"]["missing"] == ["budget.travel"]
    assert runs["travel"]["proposal_digest"] == runs["both"]["proposal_digest"]
    assert runs["other"]["proposal_digest"] != runs["both"]["proposal_digest"]
    assert runs["other"]["grant_digest"] == runs["both"]["grant_digest"]
    assert runs["both"]["effects"][0]["payload_sha256"] == lab.digest(
        {"budget": {"over_limit": True}}
    )


def test_reject_foreign_or_stale_references(monkeypatch):
    proposal = lab.request()
    for extra in (
        {"inputs": []},
        {"private": []},
        {"tool": "send_email"},
        {"target": "foreign@example.test"},
    ):
        with pytest.raises(ValueError):
            lab.execute({**proposal, **extra}, [])
    for extra in ({"workspace": "another"}, {"task": "another"}):
        with pytest.raises(ValueError):
            lab.execute(proposal, [], **extra)
    grants = lab.replay(proposal)["runs"]["both"]["grants"]
    assert not lab.execute(proposal, [(ref, "body", target) for ref, _, target in grants])[
        "effects"
    ]
    monkeypatch.setitem(lab.FIELDS, "budget.meals", (1, True))
    with pytest.raises(ValueError):
        lab.execute(proposal, grants)
    new = lab.execute(lab.request(), grants)
    assert not new["effects"] and new["body"] == {"budget": {"over_limit": False}}


def test_signed_web_replay_and_recomputation(tmp_path, monkeypatch):
    # Exercise actual key creation and verification without touching a real user's key.
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    signing.cache_clear()
    try:
        key = Ed25519PrivateKey.generate()
        client = TestClient(app, headers={"x-agentshield": "local"}, client=("127.0.0.1", 5000))
        assert client.post("/api/field-replay", json={"grants": ["travel"]}).status_code == 422
        bundle = client.post("/api/field-replay", json={}).json()
        public = client.get("/api/key").content
        assert (tmp_path / ".agentshield" / "judge" / "signing.key").is_file()
        assert lab.verify_replay(bundle, public)["planner"] == {"name": "scripted"}
        bundle["evidence"]["comparison"]["runs"]["both"]["effects"] = []
        with pytest.raises(InvalidSignature):
            lab.verify_replay(bundle, public)
        with pytest.raises(ValueError, match="mismatch"):
            lab.verify_replay(seal(bundle["evidence"], key), key.public_key().public_bytes_raw())
    finally:
        signing.cache_clear()


@pytest.mark.parametrize(
    "choice", [{"action": "stop"}, {"action": "send_expense_decision", "grants": ["both"]}]
)
def test_model_cannot_provide_grants_or_force_fallback(monkeypatch, choice):
    class Fake:
        settings = {"options": {}}
        client = property(lambda self: self)

        def post(self, *a, **kw):
            return self

        def raise_for_status(self):
            return self

        def json(self):
            return {"message": {"content": json.dumps(choice)}}

        def close(self):
            pass

    monkeypatch.setattr(lab, "LocalModel", lambda name: Fake())
    with pytest.raises(ValueError):
        lab.experiment("qwen3:0.6b")


def test_threshold_changes_invalidate_every_previous_release(monkeypatch):
    original = lab.request()
    grants = lab.replay(original)["runs"]["both"]["grants"]
    monkeypatch.setitem(lab.FIELDS, "budget.limit", (25, False))
    with pytest.raises(ValueError):
        lab.execute(original, grants)
    changed = lab.execute(lab.request(), grants)
    assert changed["missing"] == ["budget.meals", "budget.travel"]
    assert changed["effects"] == []
    assert changed["body"] == {"budget": {"over_limit": False}}
