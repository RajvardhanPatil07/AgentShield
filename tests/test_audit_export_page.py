"""Regression coverage for complete, actor-authorized retained journal exports."""

import hashlib
import json
import time

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from agentshield import enterprise
from agentshield.local import app
from agentshield.outbox import Outbox, digest

ORIGIN = "https://review.example.test:8443"
OPERATOR = {"Authorization": "Bearer " + "o" * 40}
AGENT = {"Authorization": "Bearer " + "a" * 40}


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    service = Outbox(
        tmp_path / "delivery",
        {
            "tenant": "audit",
            "daily_limit": 5,
            "accounts": {
                "operator": {"role": "operator", "digest": digest("o" * 40)},
                "agent": {"role": "agent", "digest": digest("a" * 40)},
            },
            "destination": {"kind": "webhook", "url": "https://mock.example.test/send"},
        },
        Fernet.generate_key(),
    )
    monkeypatch.setitem(app.state._state, "outbox", service)
    client = TestClient(app, base_url="http://localhost", client=("127.0.0.1", 3200))
    return service, client


def append(service, n):
    with service.transaction() as db:
        db.executemany(
            "INSERT INTO journal(at,id,actor,state) VALUES(?,?,?,?)",
            [(int(time.time()), None, "system", "heartbeat") for _ in range(n)],
        )


def verify_checksum(page):
    data = json.dumps(page["events"], separators=(",", ":"), sort_keys=True).encode()
    assert page["page_sha256"] == hashlib.sha256(data).hexdigest()


def test_legacy_export_discloses_truncation_and_can_recover_older_records(ledger):
    service, client = ledger
    append(service, 10001)
    response = client.get("/outbox/audit", headers=OPERATOR)
    assert response.status_code == 200
    page = response.json()
    assert page["scope"] == "retained_journal"
    assert page["retained_total"] == page["snapshot_total"] == 10001
    assert page["returned"] == len(page["events"]) == 10000
    assert page["truncated"] and page["next_before"] == 2
    assert page["anchor"] == 10001
    verify_checksum(page)
    # A newer event must not appear in continuation pages or shift older entries.
    append(service, 1)
    next_page = client.get(
        "/outbox/audit/page",
        params={"anchor": page["anchor"], "before": page["next_before"]},
        headers=OPERATOR,
    ).json()
    assert next_page["returned"] == 1 and next_page["events"][0]["seq"] == 1
    assert next_page["snapshot_total"] == 10001 and next_page["retained_total"] == 10002
    assert not next_page["truncated"] and next_page["next_before"] is None
    verify_checksum(next_page)


def test_audit_cursor_bounds_retention_and_operator_authorization(ledger):
    service, client = ledger
    append(service, 5)
    path = "/outbox/audit/page"
    assert client.get(path, headers=AGENT).status_code == 403
    first = client.get(path, params={"limit": 2}, headers=OPERATOR).json()
    assert [r["seq"] for r in first["events"]] == [5, 4]
    with service.transaction() as db:
        db.execute("DELETE FROM journal WHERE seq=1")
    page = client.get(path, headers=OPERATOR, params={"limit": 2, "before": 4, "anchor": 5}).json()
    assert [r["seq"] for r in page["events"]] == [3, 2]
    assert page["snapshot_total"] == 4 and page["oldest_retained_sequence"] == 2
    assert not page["truncated"]
    for query in (
        "limit=0",
        "limit=1001",
        "limit=2&limit=3",
        "secret=token",
        "before=2",
        "anchor=999",
        "anchor=5&before=6",
        "anchor=-1",
    ):
        assert client.get(path + "?" + query, headers=OPERATOR).status_code == 422


def test_enterprise_allows_only_explicit_read_only_audit_query(ledger, monkeypatch):
    service, _ = ledger

    class FakeIdentity:
        def verify(self, token):
            return ("operator", "operator") if token == "o" * 40 else ("agent", "agent")

    monkeypatch.setattr(enterprise, "load", lambda: (service, FakeIdentity(), ORIGIN))
    client = TestClient(enterprise.create_app(), base_url=ORIGIN)
    append(service, 3)
    assert client.get("/outbox/audit/page?limit=2", headers=OPERATOR).status_code == 200
    assert client.get("/outbox/audit/page?limit=2", headers=AGENT).status_code == 403
    assert client.get("/outbox/audit/page?limit=2&limit=3", headers=OPERATOR).status_code == 403
    assert client.get("/outbox/audit/page?unexpected=2", headers=OPERATOR).status_code == 403
    assert client.get("/healthz?limit=2").status_code == 403
    assert client.post("/outbox/control/pause?limit=2", headers=OPERATOR).status_code == 403
