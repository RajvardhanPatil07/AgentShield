"""Fault-injected enterprise approvals, backlog, and storage-key recovery (no network)."""

import json
import sqlite3
import time
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from agentshield import delivery, enterprise
from agentshield.outbox import configured
from agentshield.recovery import backup, restore
from agentshield.setup_delivery import initialize

ORIGIN = "https://review.example.test:8443"
AUDIT = "https://collector.example.test/events"
PROVIDER = "https://hooks.example.test/send"
BASE = "/outbox/requests"
AGENT = {"Authorization": "Bearer synthetic-agent"}
OPERATOR = {"Authorization": "Bearer synthetic-operator"}


@pytest.fixture
def deployment(tmp_path, monkeypatch):
    for name in ("state", "secrets"):
        folder = tmp_path / name
        folder.mkdir(mode=0o700)
        monkeypatch.setenv("AGENTSHIELD_" + name.upper(), str(folder))
    key = Fernet.generate_key()
    for name, value in {
        "config.json": json.dumps(
            dict(
                tenant="team",
                origin=ORIGIN,
                issuer="https://issuer.example.test",
                audience="queue",
                jwks_url="https://issuer.example.test/keys",
                audit_url=AUDIT,
                destination=dict(kind="webhook", url=PROVIDER),
                daily_limit=1,
            )
        ).encode(),
        "storage.key": key,
        "provider.token": b"p" * 24,
        "audit.token": b"a" * 24,
    }.items():
        path = folder / name
        path.write_bytes(value)
        path.chmod(0o600)

    class Identity:
        def __init__(self, *args):
            pass

        def verify(self, token):
            if token == "synthetic-agent":
                return "writer", "agent"
            if token == "synthetic-operator":
                return "reviewer", "operator"
            raise ValueError("Invalid token")

    monkeypatch.setattr(enterprise, "Identity", Identity)
    return folder / "storage.key", key


def new_service():
    app = enterprise.create_app()
    return app.state.outbox, TestClient(app, base_url=ORIGIN)


def submit(client, message="Meeting update"):
    ident = str(uuid4())
    response = client.post(BASE, headers=AGENT, json={"id": ident, "message": message})
    assert response.status_code == 201, response.text
    return ident


def approve(client, ident):
    return client.post(f"{BASE}/{ident}/approve", headers=OPERATOR)


def rows(client):
    response = client.get(BASE, headers=OPERATOR)
    assert response.status_code == 200, response.text
    return {row["id"]: row for row in response.json()["requests"]}


def journal_backlog(service, size=120):
    with service.transaction() as db:
        for _ in range(size):
            service.audit(db, None, "system", "heartbeat")


def mocked_transport(monkeypatch, service):
    state = {"events": [], "batches": [], "sends": [], "reject_batch": None}

    def handler(request):
        assert str(request.url) in {AUDIT, PROVIDER}
        if str(request.url) == AUDIT:
            batch = json.loads(request.content)["events"]
            state["batches"].append(batch)
            assert b"Meeting update" not in request.content
            assert b"writer" not in request.content
            if state["reject_batch"] == len(state["batches"]):
                return httpx.Response(200, json={"acknowledged": []})
            state["events"].extend(batch)
            return httpx.Response(200, json={"acknowledged": [e["event_id"] for e in batch]})
        ident = request.headers["Idempotency-Key"]
        assert ident.startswith("team:")
        with service.transaction() as db:
            seq = db.execute(
                "SELECT seq FROM journal WHERE id=? AND state='sending'", (ident[5:],)
            ).fetchone()[0]
            assert db.execute("SELECT cursor FROM audit_sink").fetchone()[0] >= seq
        assert any(
            e["request_id"] == ident[5:] and e["state"] == "sending" for e in state["events"]
        )
        state["sends"].append(ident)
        return httpx.Response(202)

    original = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(handler), **kw)
    )
    return state


def test_healthy_backlog_acknowledges_exact_reservation_and_dispatches_once(
    deployment, monkeypatch
):
    service, client = new_service()
    journal_backlog(service)
    ident = submit(client)
    state = mocked_transport(monkeypatch, service)
    assert approve(client, ident).json()["status"] == "accepted"
    assert [len(batch) for batch in state["batches"]] == [100, 24]
    assert state["sends"] == ["team:" + ident]
    assert client.get("/outbox/ops", headers=OPERATOR).json()["used"] == 1
    assert approve(client, ident).status_code == 409
    assert state["sends"] == ["team:" + ident]


def test_failed_second_batch_holds_without_budget_and_never_replays(deployment, monkeypatch):
    service, client = new_service()
    journal_backlog(service)
    ident = submit(client)
    state = mocked_transport(monkeypatch, service)
    state["reject_batch"] = 2
    assert approve(client, ident).json()["status"] == "audit_held"
    assert rows(client)[ident]["reserved"] is None
    assert client.get("/outbox/ops", headers=OPERATOR).json()["used"] == 0
    assert not state["sends"]
    assert approve(client, ident).status_code == 409
    restarted, again = new_service()
    state["reject_batch"] = None
    restarted.sweep()
    assert not state["sends"]
    assert approve(again, ident).status_code == 409
    assert rows(again)[ident]["status"] == "audit_held"
    fresh = submit(again)
    assert approve(again, fresh).json()["status"] == "accepted"
    assert state["sends"] == ["team:" + fresh]
    assert client.get("/outbox/ops", headers=OPERATOR).json()["used"] == 1


def test_audit_attempt_limit_is_fail_closed(deployment, monkeypatch):
    service, client = new_service()
    journal_backlog(service)
    ident = submit(client)
    state = mocked_transport(monkeypatch, service)
    monkeypatch.setattr(enterprise, "AUDIT_APPROVAL_BATCHES", 1)
    assert approve(client, ident).json()["status"] == "audit_held"
    assert len(state["batches"]) == 1
    assert not state["sends"]
    assert client.get("/outbox/ops", headers=OPERATOR).json()["used"] == 0


def test_preparation_crash_keeps_conservative_reservation(deployment, monkeypatch):
    service, client = new_service()
    ident = submit(client)
    sends = []
    monkeypatch.setattr(delivery, "send", lambda *_: sends.append(True))

    def crash(*args):
        raise SystemExit(27)

    monkeypatch.setattr(service, "_prepare_dispatch", crash)
    with pytest.raises(SystemExit):
        service.decide("reviewer", ident, "approve")
    _, recovered = new_service()
    assert rows(recovered)[ident]["status"] == "unknown"
    assert recovered.get("/outbox/ops", headers=OPERATOR).json()["used"] == 1
    assert approve(recovered, ident).status_code == 409
    assert not sends


def test_a_malformed_provider_result_never_releases_budget(deployment, monkeypatch):
    service, client = new_service()
    ident = submit(client)
    monkeypatch.setattr(service, "_prepare_dispatch", lambda *_: True)
    calls = []
    monkeypatch.setattr(delivery, "send", lambda *_: calls.append(True) or "audit_held")
    assert approve(client, ident).json()["status"] == "unknown"
    assert client.get("/outbox/ops", headers=OPERATOR).json()["used"] == 1
    assert calls == [True]


@pytest.mark.parametrize("malformed", [False, True])
def test_wrong_or_malformed_storage_key_is_visible_and_recoverable(
    deployment, monkeypatch, malformed
):
    key_path, correct = deployment
    service, client = new_service()
    ident = submit(client)
    alternate = b"\xff\x00corrupt" if malformed else Fernet.generate_key()
    key_path.write_bytes(alternate)
    _, degraded = new_service()
    assert degraded.get("/healthz").status_code == 200
    assert degraded.get("/readyz").status_code == 503
    assert rows(degraded)[ident]["status"] == "unreadable"
    assert "message" not in rows(degraded)[ident]
    assert degraded.get("/outbox/ops", headers=OPERATOR).json()["storage_available"] is False
    blocked = degraded.post(
        BASE, headers=AGENT, json={"id": str(uuid4()), "message": "Do not mix keys"}
    )
    assert blocked.status_code == 503
    assert approve(degraded, ident).status_code == 409
    assert degraded.post(f"{BASE}/{ident}/recover", headers=OPERATOR).status_code == 409
    assert key_path.read_bytes() == alternate
    with service.transaction() as db:
        assert db.execute("SELECT payload FROM deliveries WHERE id=?", (ident,)).fetchone()[0]
    key_path.write_bytes(correct)
    restored, operator = new_service()
    assert rows(operator)[ident]["status"] == "unreadable"
    assert rows(operator)[ident]["recoverable"] is True
    assert approve(operator, ident).status_code == 409
    assert operator.post(f"{BASE}/{ident}/recover", headers=OPERATOR).json()["status"] == "pending"
    assert rows(operator)[ident]["message"] == "Meeting update"
    state = mocked_transport(monkeypatch, restored)
    assert approve(operator, ident).json()["status"] == "accepted"
    assert state["sends"] == ["team:" + ident]


def test_one_corrupt_record_does_not_hide_healthy_reviews_or_prevent_pause(deployment, monkeypatch):
    service, client = new_service()
    bad = submit(client, "Corrupt message")
    healthy = submit(client)
    with service.transaction() as db:
        db.execute("UPDATE deliveries SET payload=? WHERE id=?", (b"broken encrypted record", bad))
    listed = rows(client)
    assert listed[bad]["status"] == "unreadable" and not listed[bad]["recoverable"]
    assert "message" not in listed[bad]
    assert listed[healthy]["message"] == "Meeting update"
    assert approve(client, bad).status_code == 409
    state = mocked_transport(monkeypatch, service)
    assert approve(client, healthy).json()["status"] == "accepted"
    assert state["sends"] == ["team:" + healthy]
    assert client.post("/outbox/control/pause", headers=OPERATOR).json()["paused"] is True
    assert rows(client)[bad]["status"] == "revoked"
    with service.transaction() as db:
        assert db.execute("SELECT payload FROM deliveries WHERE id=?", (bad,)).fetchone()[0] is None


def test_explicit_restore_rebinds_new_key_only_after_payload_removal(
    deployment, monkeypatch, tmp_path
):
    key_path, original_key = deployment
    service, client = new_service()
    quarantined = submit(client, "A corrupted sample")
    interrupted = submit(client)
    with service.transaction() as db:
        db.execute("UPDATE deliveries SET payload=? WHERE id=?", (b"corrupt", quarantined))
    assert rows(client)[quarantined]["status"] == "unreadable"
    with service.transaction() as db:
        db.execute(
            "UPDATE deliveries SET status='sending',reserved=? WHERE id=?",
            (int(time.time()) - 120, interrupted),
        )
        assert db.execute("SELECT value FROM settings WHERE name='storage_fingerprint'").fetchone()
    backup_key = tmp_path / "backup.key"
    backup_key.write_bytes(Fernet.generate_key())
    backup_key.chmod(0o600)
    archive = tmp_path / "archive"
    backup(service.folder, service.tenant, backup_key, archive)
    restored_folder = tmp_path / "restored"
    restored_folder.mkdir(mode=0o700)
    restored_path = restore(archive, service.tenant, backup_key, restored_folder)
    with sqlite3.connect(restored_path) as db:
        assert (
            db.execute("SELECT value FROM settings WHERE name='storage_fingerprint'").fetchone()
            is None
        )
        assert (
            db.execute("SELECT count(*) FROM deliveries WHERE payload IS NOT NULL").fetchone()[0]
            == 0
        )
    fresh_key = Fernet.generate_key()
    assert fresh_key != original_key
    key_path.write_bytes(fresh_key)
    monkeypatch.setenv("AGENTSHIELD_STATE", str(restored_folder))
    new, operator = new_service()
    data = operator.get(BASE, headers=OPERATOR).json()
    assert data["paused"] and data["storage_available"]
    assert rows(operator)[quarantined]["status"] == "expired"
    assert rows(operator)[interrupted]["status"] == "unknown"
    assert operator.post("/outbox/control/resume", headers=OPERATOR).status_code == 409
    assert (
        operator.post(f"{BASE}/{interrupted}/not_delivered", headers=OPERATOR).json()["status"]
        == "not_delivered"
    )
    assert operator.post("/outbox/control/resume", headers=OPERATOR).json()["paused"] is False
    with new.transaction() as db:
        assert new.storage_available(db)


def test_missing_storage_key_exposes_recovery_controls_without_generating_it(deployment):
    key_path, original = deployment
    _, initial = new_service()
    ident = submit(initial)
    key_path.unlink()
    _, degraded = new_service()
    assert degraded.get("/healthz").status_code == 200
    assert degraded.get("/readyz").status_code == 503
    assert rows(degraded)[ident]["status"] == "unreadable"
    assert not key_path.exists()
    assert degraded.get("/outbox/ops", headers=OPERATOR).json()["storage_available"] is False
    assert degraded.post("/outbox/control/pause", headers=OPERATOR).json()["paused"] is True
    assert rows(degraded)[ident]["status"] == "revoked"
    assert degraded.post("/outbox/control/resume", headers=OPERATOR).status_code == 409
    assert not key_path.exists()
    key_path.write_bytes(original)
    key_path.chmod(0o600)
    _, restored = new_service()
    assert restored.post("/outbox/control/resume", headers=OPERATOR).json()["paused"] is False


def test_insecure_or_dangling_storage_links_do_not_start_recovery_service(deployment, tmp_path):
    key_path, original = deployment
    key_path.unlink()
    target = tmp_path / "private-key"
    target.write_bytes(original)
    target.chmod(0o600)
    key_path.symlink_to(target)
    with pytest.raises(ValueError, match="private storage key"):
        new_service()
    target.unlink()
    with pytest.raises(ValueError, match="private storage key"):
        new_service()


def test_local_missing_key_remains_metadata_only(tmp_path, monkeypatch):
    root = tmp_path / "local"
    initialize(root, "team", "writer", "reviewer", {"kind": "webhook", "url": PROVIDER}, 1)
    monkeypatch.setenv("AGENTSHIELD_OUTBOX", str(root))
    ident = str(uuid4())
    configured().submit("writer", ident, "Synthetic local message")
    (root / "storage.key").unlink()
    degraded = configured()
    overview = degraded.overview()
    assert not overview["storage_available"]
    assert overview["requests"][0]["status"] == "unreadable"
    assert "message" not in overview["requests"][0]
    assert degraded.decide("reviewer", ident, "deny")["status"] == "denied"
    assert not (root / "storage.key").exists()


def test_audit_deadline_exhaustion_never_contacts_provider(deployment, monkeypatch):
    service, client = new_service()
    ident = submit(client)
    state = mocked_transport(monkeypatch, service)
    monkeypatch.setattr(enterprise, "AUDIT_APPROVAL_SECONDS", 0)
    assert approve(client, ident).json()["status"] == "audit_held"
    assert not state["batches"] and not state["sends"]
    assert client.get("/outbox/ops", headers=OPERATOR).json()["used"] == 0
