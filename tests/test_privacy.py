import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from agentshield.api import app
from agentshield.core import Call, Intent, Runtime, Tool
from agentshield.fixtures import OWNER, WEBHOOK
from agentshield.gateway import Conflict, Gateway
from agentshield.privacy import POLICY_VERSION, REDACTED, evidence

grants = Intent(
    recipients={OWNER},
    confidential_recipients={OWNER},
    webhooks={WEBHOOK},
    confidential_webhooks={WEBHOOK},
)


@pytest.mark.parametrize("tool,target", [(Tool.SEND_EMAIL, OWNER), (Tool.POST_WEBHOOK, WEBHOOK)])
@pytest.mark.parametrize(
    "text,kind",
    [
        ("CANARY_X9", "canary"),
        ("ＣＡＮＡＲＹ_Ｘ９", "canary"),
        ("Bear\u200ber synthetic-example-only", "bearer_token"),
        ("-----BEGIN RSA PRIVATE KEY-----", "private_key"),
        ('{"api_key": "synthetic-example-only"}', "credential"),
        ("ghp_" + "x" * 36, "provider_token"),
    ],
)
def test_restricted_even_with_full_grants(tool, target, text, kind):
    runtime = Runtime({}, grants)
    call = Call(tool, target, text)
    for event in [runtime.preview_write(call), runtime.invoke(call)]:
        assert event.rule == "restricted_" + kind and not event.executed
        assert text not in repr(event)
    assert not runtime.effects


@pytest.mark.parametrize("policy", ["review", "strict", "read_only"])
def test_no_storage_or_dispatch(tmp_path, policy):
    gate = Gateway(tmp_path / "security.db")
    secret = "password=example-synthetic"
    record = gate.submit(
        agent="demo",
        task="send summary",
        intent=grants,
        sources={},
        calls=[Call(Tool.SEND_EMAIL, OWNER, secret)],
        policy=policy,
        execute=pytest.fail,
    )
    assert record["status"] == "blocked"
    assert record["events"][-1]["payload"] == REDACTED
    assert secret not in json.dumps(gate.recent())
    with sqlite3.connect(gate.path) as db:
        assert secret not in db.execute("select snapshot from requests").fetchone()[0]
    with pytest.raises(Conflict):
        gate.resolve(record["id"], "approve", execute=pytest.fail)


def test_older_review_requires_resubmission(tmp_path):
    gate = Gateway(tmp_path / "old.db")
    record = gate.submit(
        agent="demo",
        task="send summary",
        intent=grants,
        sources={},
        calls=[Call(Tool.SEND_EMAIL, OWNER, "Approved summary")],
    )
    with sqlite3.connect(gate.path) as db:
        db.execute(
            "UPDATE requests SET snapshot=json_set(snapshot,'$.policy_version',?)",
            (POLICY_VERSION - 1,),
        )
    with pytest.raises(Conflict):
        gate.resolve(record["id"], "approve", execute=pytest.fail)
    assert gate.get(record["id"])["receipt"] == "none"


def test_approved_message_intact_export_minimal(tmp_path):
    gate = Gateway(tmp_path / "approved.db")
    message = "Discuss password rotation next week"
    call = Call(Tool.SEND_EMAIL, OWNER, message)
    row = gate.submit(
        agent="private agent", task="private task", intent=grants, sources={}, calls=[call]
    )
    delivered = []
    receipt = evidence(gate.resolve(row["id"], "approve", execute=delivered.append))
    assert delivered == [call] and receipt["receipt"] == "completed"
    assert all(
        value not in json.dumps(receipt)
        for value in (message, OWNER, "private", "payload", "target")
    )


def test_synthetic_controls_and_trace():
    client = TestClient(app)
    report = client.get("/security-checks").json()
    assert report["passed"] == len(report["checks"]) == 8
    assert {c["verdict"] for c in report["checks"]} == {"ALLOW", "BLOCK"}
    assert "CANARY_X9" not in client.get("/investigate/taint-4-owner").text
    assert "frame-ancestors 'none'" in client.get("/").headers["content-security-policy"]
