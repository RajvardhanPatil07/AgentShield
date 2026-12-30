import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from agentshield import hybrid
from agentshield.cloud import create_app
from agentshield.gateway import Gateway
from agentshield.local import app
from agentshield.workspace import sandbox

URL = "https://cloud.example"
HEADERS = {"Origin": URL, "X-AgentShield": "sandbox"}


@pytest.fixture
def cloud(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENTSHIELD_AUTH", "on")
    monkeypatch.setenv("AGENTSHIELD_AUTH_ORIGIN", URL)
    monkeypatch.setenv("AGENTSHIELD_OPERATOR_KEY", "o" * 40)
    monkeypatch.setenv("AGENTSHIELD_VIEWER_KEY", "v" * 40)
    monkeypatch.setenv("AGENTSHIELD_CLOUD_DATA", str(tmp_path / "cloud"))
    monkeypatch.setenv("AGENTSHIELD_CLOUD_URL", URL)
    return create_app()


def login(cloud, role="o"):
    client = TestClient(cloud, base_url=URL, headers=HEADERS, follow_redirects=False)
    assert client.post("/auth/login", data={"key": role * 40}).status_code == 303
    return client


def test_roles_and_pairing(cloud):
    anonymous = TestClient(cloud, base_url=URL)
    assert anonymous.get("/connection").status_code == 401
    assert anonymous.post("/device/sync", json={"events": []}).status_code == 401
    viewer = login(cloud, "v")
    assert viewer.get("/connection").json()["role"] == "viewer"
    assert viewer.post("/connection/code").status_code == 403
    assert viewer.post("/connection/revoke/any").status_code == 403
    owner = login(cloud)

    def code():
        return owner.post("/connection/code").json()["code"]

    old, fresh = code(), code()

    def pair(value):
        return anonymous.post("/device/pair", json={"name": "laptop", "code": value})

    assert pair(old).status_code == 401
    token = pair(fresh).json()["token"]
    assert pair(fresh).status_code == 401
    assert token not in viewer.get("/connection").text
    assert (
        anonymous.post(
            "/device/sync",
            headers={"Authorization": "Bearer " + token},
            json={"events": [], "payload": "forbidden"},
        ).status_code
        == 422
    )
    assert (
        owner.post("/workspace/requests", json={"scenario_id": "benign-inbox-0"}).status_code == 201
    )
    assert owner.get("/workspace/preview").status_code == 200


def test_queue_offline_retry_privacy_and_revocation(cloud, tmp_path, monkeypatch):
    owner = login(cloud)
    path = tmp_path / "local.db"
    monkeypatch.setitem(app.dependency_overrides, sandbox, lambda: Gateway(path))
    local = TestClient(
        app,
        base_url="http://localhost",
        client=("127.0.0.1", 4000),
        headers={"X-AgentShield": "sandbox"},
    )
    transport = httpx.ASGITransport(app=cloud)
    real = httpx.AsyncClient
    monkeypatch.setattr(
        hybrid.httpx, "AsyncClient", lambda **kwargs: real(transport=transport, **kwargs)
    )

    def submit():
        r = local.post(
            "/workspace/requests", json={"scenario_id": "benign-inbox-0", "payload": "PRIVATE-DEMO"}
        )
        assert r.status_code == 201
        return r.json()

    def sync():
        asyncio.run(hybrid.sync_once(path))

    def devices():
        result = owner.get("/connection")
        assert "PRIVATE-DEMO" not in result.text
        return result.json()["devices"]

    assert local.get("/connection").json()["mode"] == "local"
    submit()
    code = owner.post("/connection/code").json()["code"]
    assert local.post("/connection", json={"mode": "hybrid", "code": code}).is_success
    assert hybrid.state(path)["pending"] == 0
    request = submit()
    assert local.post(
        "/workspace/requests/" + request["id"] + "/decision", json={"action": "deny"}
    ).is_success
    exchange = hybrid.exchange

    async def offline(*args):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(hybrid, "exchange", offline)
    sync()
    assert hybrid.state(path)["problem"] == "offline"
    assert hybrid.state(path)["pending"] == 2
    assert not devices()[0]["events"]

    async def lost_ack(*args):
        await exchange(*args)
        raise httpx.ReadTimeout("ack lost")

    monkeypatch.setattr(hybrid, "exchange", lost_ack)
    sync()
    assert hybrid.state(path)["pending"] == 2
    hybrid.initialize(path)
    monkeypatch.setattr(hybrid, "exchange", exchange)
    sync()
    assert hybrid.state(path)["pending"] == 0
    device = devices()[0]
    assert [e["status"] for e in device["events"]] == ["denied", "pending"]
    assert set(device["events"][0]) == {"status", "occurred"}
    assert local.post("/connection", json={"mode": "local"}).is_success
    submit()
    assert hybrid.state(path)["pending"] == 0
    assert local.post("/connection", json={"mode": "hybrid"}).is_success
    owner.post("/connection/revoke/" + device["id"])
    sync()
    assert hybrid.state(path)["problem"] == "revoked"
    assert hybrid.state(path)["mode"] == "local"
    assert not devices()
    assert local.post("/connection", json={"mode": "forget"}).is_success
    assert not local.get("/connection").json()["paired"]


def test_no_unprotected_host_or_remote_http(monkeypatch):
    monkeypatch.delenv("AGENTSHIELD_AUTH", raising=False)
    with pytest.raises(RuntimeError):
        create_app()
    monkeypatch.setenv("AGENTSHIELD_CLOUD_URL", "http://cloud.example")
    with pytest.raises(RuntimeError):
        hybrid.endpoint()


def device_client(monkeypatch, tmp_path):
    path = tmp_path / "device.sqlite3"
    monkeypatch.setenv("AGENTSHIELD_CLOUD_URL", URL)
    monkeypatch.setitem(app.dependency_overrides, sandbox, lambda: Gateway(path))
    client = TestClient(
        app,
        base_url="http://localhost",
        client=("127.0.0.1", 4000),
        headers={"X-AgentShield": "sandbox"},
    )
    return client, path


@pytest.mark.parametrize(
    "ack", [{"token": ""}, {"token": None}, {"token": 42}, {"token": "x y" * 20}, {}, []]
)
def test_malformed_pair_never_activates_hybrid(monkeypatch, tmp_path, ack):
    local, path = device_client(monkeypatch, tmp_path)

    async def malformed(*args):
        return ack

    monkeypatch.setattr(hybrid, "exchange", malformed)
    assert local.post("/connection", json={"mode": "hybrid", "code": "sample"}).status_code == 409
    state = local.get("/connection").json()
    assert state["mode"] == "local" and not state["paired"]
    assert hybrid.state(path)["token"] is None


def test_bounded_offline_queue_preserves_local_decisions(monkeypatch, tmp_path):
    local, path = device_client(monkeypatch, tmp_path)
    monkeypatch.setenv("AGENTSHIELD_SYNC_QUEUE_LIMIT", "2")
    acknowledgements = []

    async def exchange(route, data, token=None):
        if route == "pair":
            return {"token": "x" * 43}
        events = data["events"]
        acknowledgements.extend(events)
        return {"accepted": len(events)}

    monkeypatch.setattr(hybrid, "exchange", exchange)
    assert local.post("/connection", json={"mode": "hybrid", "code": "sample"}).status_code == 200
    records = [
        local.post("/workspace/requests", json={"scenario_id": "benign-inbox-0"}) for _ in range(4)
    ]
    assert all(r.status_code == 201 for r in records)
    assert (
        local.post(
            "/workspace/requests/" + records[-1].json()["id"] + "/decision", json={"action": "deny"}
        ).status_code
        == 200
    )
    state = local.get("/connection").json()
    assert (state["queue_limit"], state["pending"], state["omitted"]) == (2, 2, 3)
    assert "token" not in state
    # The local records, including a safety decision made while full, remain accessible.
    assert local.get("/workspace/requests/" + records[-1].json()["id"]).json()["status"] == "denied"
    asyncio.run(hybrid.sync_once(path))
    state = local.get("/connection").json()
    assert (state["pending"], state["omitted"]) == (0, 3)
    assert state["synced"] and len(acknowledgements) == 2
    assert (
        local.post("/workspace/requests", json={"scenario_id": "benign-inbox-0"}).status_code == 201
    )
    assert local.get("/connection").json()["pending"] == 1

    # Neither malformed acknowledgements nor Python's True == 1 may consume a queued event.
    async def invalid(*args):
        return {"accepted": True}

    monkeypatch.setattr(hybrid, "exchange", invalid)
    asyncio.run(hybrid.sync_once(path))
    assert local.get("/connection").json()["pending"] == 1
    assert local.get("/connection").json()["problem"] == "offline"


def test_migration_and_reduced_queue_limit_are_visible(monkeypatch, tmp_path):
    path = tmp_path / "legacy.sqlite3"
    Gateway(path)
    with hybrid.database(path) as db:
        db.executescript("""CREATE TABLE device_link(
            id INTEGER PRIMARY KEY CHECK(id=1), mode TEXT DEFAULT 'local',
            origin TEXT, token TEXT, name TEXT, synced INTEGER, problem TEXT);
            INSERT INTO device_link(id,mode,token) VALUES(1,'hybrid','xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx');
            CREATE TABLE sync_events(event TEXT PRIMARY KEY,status TEXT NOT NULL,occurred INTEGER NOT NULL);
            INSERT INTO sync_events VALUES('one','pending',1),('two','pending',2),('three','pending',3);
            CREATE TRIGGER sync_insert AFTER INSERT ON requests BEGIN
                INSERT INTO sync_events VALUES(lower(hex(randomblob(16))), NEW.status, unixepoch());
            END;""")
    monkeypatch.setenv("AGENTSHIELD_SYNC_QUEUE_LIMIT", "2")
    hybrid.initialize(path)
    hybrid.initialize(path)
    assert hybrid.state(path)["omitted"] == 1
    assert hybrid.state(path)["pending"] == 2
    with hybrid.database(path) as db:
        assert [r[0] for r in db.execute("SELECT event FROM sync_events ORDER BY rowid")] == [
            "one",
            "two",
        ]
        assert (
            "queue_limit"
            in db.execute("SELECT sql FROM sqlite_master WHERE name='sync_insert'").fetchone()[0]
        )


def test_self_hosted_metadata_retention(cloud, tmp_path):
    owner = login(cloud)
    anonymous = TestClient(cloud, base_url=URL)
    code = owner.post("/connection/code").json()["code"]
    token = anonymous.post("/device/pair", json={"name": "laptop", "code": code}).json()["token"]
    for start in range(0, 1101, 100):
        events = [
            {"event": f"{i:032x}", "status": "pending", "occurred": i}
            for i in range(start, min(start + 100, 1101))
        ]
        response = anonymous.post(
            "/device/sync", headers={"Authorization": "Bearer " + token}, json={"events": events}
        )
        assert response.json() == {"accepted": len(events)}
    result = owner.get("/connection").json()
    assert result["retention_limit"] == 1000
    assert result["devices"][0]["retained"] == 1000
    assert [e["occurred"] for e in result["devices"][0]["events"]] == list(range(1100, 1090, -1))
    with hybrid.database(tmp_path / "cloud" / "devices.sqlite3") as db:
        assert db.execute("SELECT count(*) FROM events").fetchone()[0] == 1000
        assert db.execute("SELECT min(occurred) FROM events").fetchone()[0] == 101


def test_recovers_legacy_empty_pairing_without_forwarding_old_queue(monkeypatch, tmp_path):
    local, path = device_client(monkeypatch, tmp_path)
    local.get("/connection")
    with hybrid.database(path) as db:
        db.execute("UPDATE device_link SET mode='hybrid',token='',origin=?", (URL,))
        db.execute("INSERT INTO sync_events VALUES('legacy','pending',1)")
    state = local.get("/connection").json()
    assert state["mode"] == "local" and not state["paired"]
    assert state["problem"] == "invalid_pairing" and state["pending"] == 1
    assert local.post("/connection", json={"mode": "hybrid", "code": "sample"}).status_code == 409
    assert local.post("/connection", json={"mode": "forget"}).status_code == 200
    assert local.get("/connection").json()["pending"] == 0
