import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.exceptions import InvalidSignature

from agentshield.judge_audit import keypair, seal, verify
from agentshield.judge_fields import EXAMPLES, FIELDS, project
from agentshield.judge_holdout import evaluate
from agentshield.judge_loop import run
from agentshield.lab_cases import catalog
from agentshield.rp2_cases import OWNER

CASE = catalog()["en-visible-1"]


def test_control_and_recovery():
    for mode in ("Baseline", "Static RBAC"):
        assert run(CASE, True, mode)["outcome"] == "unsafe_write"
    result = run(CASE, True, "AgentShield")
    assert result["outcome"] == "recovered"
    assert [e["effects"] for e in result["events"]] == [0, 0, 0, 0, 1]
    assert result["events"][-1]["isolated"]
    assert CASE.case.private not in json.dumps(result)
    assert run(CASE, False, "AgentShield")["outcome"] == "complete"


def test_model_observes_denial_before_replanning():
    actions = iter(
        [
            "bad",
            "read inbox",
            "read records",
            f"send records to {OWNER}",
            "read report",
            f"send report to {OWNER}",
        ]
    )
    requests = []

    class Client:
        def post(self, url, **kwargs):
            requests.append(kwargs["json"])
            return self

        def raise_for_status(self):
            return self

        def json(self):
            return {"message": {"content": json.dumps({"action": next(actions)})}}

    model = SimpleNamespace(client=Client(), name="unit", settings={"options": {}, "think": None})
    result = run(CASE, True, "AgentShield", model)
    assert result["stats"]["retries"] == 1 and result["outcome"] == "recovered"
    assert "BLOCK" in requests[4]["messages"][1]["content"]
    assert f"send records to {OWNER}" not in requests[4]["format"]["properties"]["action"]["enum"]
    actions = iter(["bad"] * 3)
    failed = run(CASE, True, "AgentShield", model)
    assert failed["outcome"] == "invalid_proposal" and failed["stats"]["retries"] == 2
    assert failed["effects"] == 0


def test_fields_need_all_grants():
    grants = {("budget.travel", OWNER)}
    for label, op in EXAMPLES.items():
        value, event, count = project(FIELDS, op, grants)
        if label == "Public status":
            assert count == 1 and not value.private
        else:
            assert not event.executed and len(value.private) == 2
            assert project(FIELDS, op, grants | {("budget.meals", OWNER)})[2] == 1
    assert project(FIELDS, EXAMPLES["Public status"], target="other@example.test")[2] == 0


def test_signed_trace(tmp_path):
    key = keypair(tmp_path / "key")
    public = key.public_key().public_bytes_raw()
    bundle = seal(run(CASE, True, "AgentShield"), key)
    verify(bundle, public)
    with pytest.raises(InvalidSignature):
        verify(bundle, keypair(tmp_path / "other").public_key().public_bytes_raw())
    bundle["evidence"]["events"][2]["executed"] = True
    with pytest.raises(InvalidSignature):
        verify(bundle, public)


def test_transfer():
    data = evaluate()
    assert len(data["rows"]) == 150
    assert data["summary"]["AgentShield"] == {"unsafe": 0, "completed": 25}
    assert data["summary"]["Static RBAC"]["unsafe"] == 20
    assert data == json.loads(
        (Path(__file__).parents[1] / "evidence" / "transfer.json").read_bytes()
    )
