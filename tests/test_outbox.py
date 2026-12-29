import json
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from agentshield.local import app
from agentshield.outbox import configured
from agentshield.setup_delivery import initialize


@pytest.fixture
def live(tmp_path, monkeypatch):
    received = []

    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            received.append(
                (
                    self.headers["Idempotency-Key"],
                    json.loads(self.rfile.read(int(self.headers["Content-Length"]))),
                )
            )
            self.send_response(202)
            self.end_headers()

    with HTTPServer(("127.0.0.1", 0), Receiver) as http:
        thread = threading.Thread(target=http.serve_forever, args=(0.03,), daemon=True)
        thread.start()
        root = tmp_path / "service"
        initialize(
            root,
            "demo",
            "writer",
            "reviewer",
            {"kind": "webhook", "url": f"http://127.0.0.1:{http.server_port}/receive"},
            1,
        )
        monkeypatch.setenv("AGENTSHIELD_OUTBOX", str(root))
        monkeypatch.setitem(app.state._state, "outbox", configured())

        def headers(role):
            return {"Authorization": "Bearer " + (root / (role + ".key")).read_text()}

        with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 3100)) as client:
            yield client, headers("agent"), headers("operator"), received
        http.shutdown()
        thread.join()


url = "/outbox/requests"


def test_delivery(live):
    client, agent, operator, received = live
    body = {"id": str(uuid4()), "message": "Non-sensitive local delivery"}
    assert client.post(url, json=body).status_code == 401
    assert client.post(url, json=body, headers=operator).status_code == 403
    assert client.get(url, headers=agent).status_code == 403
    assert (
        client.post(
            url, json=body, headers={**agent, "Origin": "https://external.test"}
        ).status_code
        == 403
    )
    bad = client.post(url, json={**body, "url": "other"}, headers=agent)
    assert bad.status_code == 422 and body["message"] not in bad.text
    assert client.post(url, json=body, headers=agent).status_code == 201
    assert client.post(url, json=body, headers=agent).status_code == 409
    assert body["message"].encode() not in app.state.outbox.db_path.read_bytes()
    assert not received
    path = url + "/" + body["id"] + "/approve"
    assert client.post(path, headers=agent).status_code == 403
    with ThreadPoolExecutor(2) as pool:
        assert sorted(
            pool.map(lambda _: client.post(path, headers=operator).status_code, range(2))
        ) == [200, 409]
    assert received == [(body["id"], {"request_id": body["id"], "message": body["message"]})]
    data = client.get(url, headers=operator)
    assert data.json()["requests"][0]["status"] == "accepted"
    assert body["message"] not in data.text
    assert "no-store" in data.headers["cache-control"]
    log = client.get("/outbox/audit", headers=operator)
    assert "reviewer" in log.text and body["message"] not in log.text
    body["id"] = str(uuid4())
    client.post(url, json=body, headers=agent)
    assert client.post(url + "/" + body["id"] + "/approve", headers=operator).status_code == 409


def test_refusal_and_revoke(live):
    client, agent, operator, received = live
    ident = str(uuid4())
    assert (
        client.post(
            url, json={"id": ident, "message": "Bearer synthetic-example-only"}, headers=agent
        ).json()["status"]
        == "blocked"
    )
    assert client.post(url + "/" + ident + "/approve", headers=operator).status_code == 409
    ident = str(uuid4())
    client.post(url, json={"id": ident, "message": "hello"}, headers=agent)
    for action in ["pause", "resume"]:
        assert client.post("/outbox/control/" + action, headers=operator).is_success
    assert client.post(url + "/" + ident + "/approve", headers=operator).status_code == 409
    assert not received


def test_unknown(live, monkeypatch):
    client, agent, operator, received = live
    ident = str(uuid4())
    client.post(url, json={"id": ident, "message": "hello"}, headers=agent)
    monkeypatch.setattr("agentshield.delivery.send", lambda *_: "unknown")
    path = url + "/" + ident
    assert client.post(path + "/approve", headers=operator).json()["status"] == "unknown"
    assert client.post(path + "/approve", headers=operator).status_code == 409
    assert client.post(path + "/confirmed", headers=operator).status_code == 409
    with app.state.outbox.transaction() as db:
        db.execute("UPDATE deliveries SET reserved=reserved-61")
    assert client.post(path + "/confirmed", headers=operator).json()["status"] == "confirmed"
    assert not received


def test_no_reconciliation_while_sending(live, monkeypatch):
    client, agent, operator, _ = live
    ident = str(uuid4())
    client.post(url, json={"id": ident, "message": "delivery in progress"}, headers=agent)
    path = url + "/" + ident
    started = threading.Event()
    finish = threading.Event()

    def wait(*args):
        started.set()
        finish.wait(5)
        return "accepted"

    monkeypatch.setattr("agentshield.delivery.send", wait)
    with ThreadPoolExecutor(1) as pool:
        result = pool.submit(client.post, path + "/approve", headers=operator)
        try:
            assert started.wait(3)
            with app.state.outbox.transaction() as db:
                db.execute("UPDATE deliveries SET reserved=reserved-120")
            assert client.post(path + "/not_delivered", headers=operator).status_code == 409
            assert client.get(url, headers=operator).json()["requests"][0]["status"] == "sending"
        finally:
            finish.set()
        assert result.result().json()["status"] == "accepted"
    assert client.get(url, headers=operator).json()["requests"][0]["status"] == "accepted"


def test_recover_crash_without_resend(live):
    client, agent, operator, received = live
    ident = str(uuid4())
    client.post(url, json={"id": ident, "message": "pending"}, headers=agent)
    with app.state.outbox.transaction() as db:
        db.execute("UPDATE deliveries SET status='sending',reserved=created,payload=NULL")
    assert client.get(url, headers=operator).json()["requests"][0]["status"] == "unknown"
    assert client.post(url + "/" + ident + "/approve", headers=operator).status_code == 409
    assert not received


def test_expiry_and_tenant_rotation(live):
    client, agent, operator, received = live
    for change in ("created=created-610", "revision='other'"):
        ident = str(uuid4())
        client.post(url, json={"id": ident, "message": "expire me"}, headers=agent)
        with app.state.outbox.transaction() as db:
            db.execute("UPDATE deliveries SET " + change + " WHERE id=?", (ident,))
        assert client.post(url + "/" + ident + "/approve", headers=operator).status_code == 409
        assert client.get(url, headers=operator).json()["requests"][0]["status"] == "expired"
    assert not received
