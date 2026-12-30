import json
import time
from uuid import uuid4

import httpx
import jwt
import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from agentshield.enterprise import create_app

ORIGIN = "https://review.example.test:8443"
CONFIG = dict(
    tenant="team",
    origin=ORIGIN,
    issuer="https://issuer.example.test",
    audience="queue",
    jwks_url="https://issuer.example.test/keys",
    audit_url="https://collector.example.test/events",
    destination=dict(kind="webhook", url="https://hooks.example.test/send"),
    daily_limit=3,
)
PATH = "/outbox/requests"


@pytest.fixture
def deployment(tmp_path, monkeypatch):
    for name in ("state", "secrets"):
        folder = tmp_path / name
        folder.mkdir(mode=0o700)
        monkeypatch.setenv("AGENTSHIELD_" + name.upper(), str(folder))
    for name, value in {
        "config.json": json.dumps(CONFIG),
        "storage.key": Fernet.generate_key().decode(),
        "provider.token": "p" * 24,
        "audit.token": "a" * 24,
    }.items():
        path = folder / name
        path.write_text(value)
        path.chmod(0o600)
    return folder


def test_permissions(deployment):
    (deployment / "storage.key").chmod(0o644)
    with pytest.raises(ValueError):
        create_app()


def test_boundary(deployment):
    c = TestClient(create_app(), base_url=ORIGIN)
    for path in ["/", "/assets/app.js", "/assets/deliveries.js", "/assets/style.css", "/healthz"]:
        assert c.get(path).status_code == 200
    assert c.get("/readyz").status_code == 503
    for path in ["/docs", "/scenarios", "/dashboard", "/openapi.json"]:
        assert c.get(path).status_code == 404
    assert c.get(PATH).status_code == 401
    assert c.get(PATH, headers={"origin": "https://evil.test"}).status_code == 403
    assert c.get(PATH, headers={"host": "localhost"}).status_code == 403
    assert c.get("http://review.example.test:8443/healthz").status_code == 403
    assert c.post(PATH, content="x" * 33000).status_code == 413


@pytest.mark.parametrize("ack", [True, False])
def test_send(deployment, monkeypatch, ack):
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key()))

    def auth(role, subject):
        now = int(time.time())
        claims = dict(
            iss=CONFIG["issuer"],
            aud="queue",
            iat=now,
            exp=now + 120,
            sub=subject,
            tenant_id="team",
            agentshield_role=role,
        )
        token = jwt.encode(
            claims, private, algorithm="RS256", headers={"kid": "k", "typ": "at+jwt"}
        )
        return {"Authorization": "Bearer " + token}

    agent = auth("agent", "a")
    op = auth("operator", "b")
    app = create_app()
    client = TestClient(app, base_url=ORIGIN)
    events = []
    sends = []

    def handle(req):
        if str(req.url) == CONFIG["jwks_url"]:
            return httpx.Response(
                200, json={"keys": [dict(public, kid="k", use="sig", alg="RS256")]}
            )
        if str(req.url) == CONFIG["audit_url"]:
            assert req.headers["authorization"] == "Bearer " + "a" * 24
            assert b"Meeting update" not in req.content
            batch = json.loads(req.content)["events"]
            events.extend(batch)
            return httpx.Response(
                200, json={"acknowledged": [e["event_id"] for e in batch] if ack else []}
            )
        assert str(req.url) == CONFIG["destination"]["url"]
        assert req.headers["authorization"] == "Bearer " + "p" * 24
        assert events[-1]["state"] == "sending"
        sends.append(req.headers["idempotency-key"])
        return httpx.Response(202)

    original = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(handle), **kw)
    )
    ident = str(uuid4())
    proposal = {"id": ident, "message": "Meeting update"}
    assert client.post(PATH, json=proposal, headers=agent).status_code == 201
    assert client.get(PATH, headers=agent).status_code == 403
    assert client.get(PATH, headers=op).json()["requests"][0]["message"] == "Meeting update"
    action = PATH + "/" + ident + "/approve"
    assert client.post(action, headers=auth("operator", "a")).status_code == 403
    assert client.post(action, headers=op).json()["status"] == ("accepted" if ack else "audit_held")
    assert client.post(action, headers=op).status_code == 409
    assert sends == (["team:" + ident] if ack else [])
    assert client.get("/outbox/ops", headers=op).json()["used"] == (1 if ack else 0)
    assert client.post("/outbox/control/pause", headers=op).json()["paused"]
    assert create_app().state.outbox.overview()["paused"]


def test_recovery_gate_and_tenant_binding(deployment):
    service = create_app().state.outbox
    ident = str(uuid4())
    service.submit("first", ident, "Review schedule")
    with service.transaction() as db:
        db.execute("UPDATE deliveries SET status='sending',reserved=?", (int(time.time()) - 100,))
        db.execute("UPDATE settings SET value='1' WHERE name='paused'")
    from agentshield import outbox

    restarted = create_app().state.outbox
    with pytest.raises(outbox.HTTPException, match="Reconcile"):
        outbox.control("resume", (restarted, "reviewer"))
    restarted.decide("reviewer", ident, "confirmed")
    assert not outbox.control("resume", (restarted, "reviewer"))["paused"]
    (deployment / "config.json").write_text(json.dumps(dict(CONFIG, tenant="other")))
    with pytest.raises(ValueError):
        create_app()


def test_retention_only_removes_acknowledged_events(deployment, monkeypatch):
    s = create_app().state.outbox
    with s.transaction() as db:
        db.execute("UPDATE journal SET at=1")
        db.execute("UPDATE audit_sink SET cursor=1")
        s.audit(db, None, "system", "pause")
        db.execute("UPDATE journal SET at=1")
    monkeypatch.setattr(s.sink, "flush", lambda: 0)
    s.sweep()
    with s.transaction() as db:
        assert [r[0] for r in db.execute("SELECT seq FROM journal ORDER BY seq")] == [2, 3]
