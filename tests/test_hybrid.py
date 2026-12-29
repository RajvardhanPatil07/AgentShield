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
