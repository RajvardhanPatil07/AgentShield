"""Delivery console cursor and caller-scoped receipt regressions (no provider I/O)."""

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from agentshield.local import app
from agentshield.outbox import Outbox, digest

PATH = "/outbox/requests"


@pytest.fixture
def queue(tmp_path, monkeypatch):
    tokens = {name: name * 40 for name in ("a", "b", "o")}
    accounts = {
        name: {"role": "operator" if name == "o" else "agent", "digest": digest(token)}
        for name, token in tokens.items()
    }
    service = Outbox(
        tmp_path,
        {
            "tenant": "test",
            "accounts": accounts,
            "destination": {"kind": "webhook", "url": "http://127.0.0.1:9/inert"},
            "daily_limit": 10,
        },
        Fernet.generate_key(),
    )
    monkeypatch.setitem(app.state._state, "outbox", service)
    headers = {name: {"Authorization": "Bearer " + token} for name, token in tokens.items()}
    yield TestClient(app, base_url="http://localhost", client=("127.0.0.1", 3999)), service, headers


def seed(service, status, count):
    ids = [str(uuid4()) for _ in range(count)]
    now = int(time.time())
    # Seed a multi-hour ledger without defeating the public hourly submit cap.
    # These are synthetic rows only. No delivery function is called.
    with service.transaction() as db:
        for ident in ids:
            payload = (
                service.cipher.encrypt(
                    json.dumps([ident, "a", service.revision, "Synthetic review"]).encode()
                )
                if status == "pending"
                else None
            )
            db.execute(
                "INSERT INTO deliveries VALUES(?,?,?,?,?,?,?,?)",
                (
                    ident,
                    "a",
                    payload,
                    service.revision,
                    now,
                    status,
                    now - 61 if status == "unknown" else None,
                    "trusted_grant",
                ),
            )
    return ids


@pytest.mark.parametrize("status", ["unknown", "pending"])
def test_all_505_requests_reachable_with_cursor_and_global_counts(queue, status):
    client, service, headers = queue
    ids = seed(service, status, 505)
    auth = headers["o"]
    legacy = client.get(PATH, headers=auth).json()
    assert len(legacy["requests"]) == 500 and legacy["truncated"]
    assert legacy["total"] == legacy["status_counts"][status] == 505
    query = {"status": status, "limit": 100}
    page = client.get(PATH + "/page", headers=auth, params=query).json()
    assert page["filtered_total"] == page["total"] == 505
    visible = [r["id"] for r in page["requests"]]
    assert page["requests"][0]["id"] == ids[-1]
    assert bool(page["requests"][0].get("reconcile_after")) == (status == "unknown")
    assert ("message" in page["requests"][0]) == (status == "pending")
    newer = seed(service, status, 1)[0]
    first_next = client.get(
        PATH + "/page", headers=auth, params={**query, "cursor": page["next_cursor"]}
    ).json()
    assert first_next["new_count"] == 1 and first_next["status_counts"][status] == 506
    back = client.get(
        PATH + "/page", headers=auth, params={**query, "cursor": first_next["previous_cursor"]}
    ).json()
    assert [r["id"] for r in back["requests"]] == visible
    while page["next_cursor"]:
        page = client.get(
            PATH + "/page", headers=auth, params={**query, "cursor": page["next_cursor"]}
        ).json()
        visible.extend(r["id"] for r in page["requests"])
    assert visible == list(reversed(ids)) and newer not in visible
    found = client.get(PATH + "/page", headers=auth, params={"status": "all", "q": ids[0]}).json()
    assert found["filtered_total"] == 1 and found["requests"][0]["id"] == ids[0]
    assert (
        client.get(PATH + "/page", headers=auth, params={"q": "Synthetic review"}).status_code
        == 422
    )
    assert client.get(PATH + "/page", headers=headers["a"]).status_code == 403
    assert client.get(PATH + "/page").status_code == 401


def test_agent_receipt_is_own_status_only_and_safe_during_inflight_send(queue, monkeypatch):
    client, service, headers = queue
    ident = str(uuid4())
    proposal = {"id": ident, "message": "Private synthetic text"}
    assert client.post(PATH, json=proposal, headers=headers["a"]).status_code == 201
    receipt = PATH + "/" + ident + "/receipt"
    assert client.get(receipt, headers=headers["a"]).json() == {"id": ident, "status": "pending"}
    assert client.get(receipt, headers=headers["b"]).status_code == 404
    assert client.get(receipt, headers=headers["o"]).status_code == 403
    assert client.get(receipt).status_code == 401
    assert (
        client.get(PATH + "/" + str(uuid4()) + "/receipt", headers=headers["a"]).status_code == 404
    )

    started, finish = threading.Event(), threading.Event()

    def stalled(*_):
        started.set()
        finish.wait(5)
        return "unknown"

    monkeypatch.setattr(service, "_deliver", stalled)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(client.post, PATH + "/" + ident + "/approve", headers=headers["o"])
        try:
            assert started.wait(3)
            assert client.get(receipt, headers=headers["a"]).json() == {
                "id": ident,
                "status": "sending",
            }
            listed = client.get(PATH + "/page", headers=headers["o"]).json()
            assert listed["requests"][0]["status"] == "sending"
            assert "message" not in listed["requests"][0]
        finally:
            finish.set()
        assert future.result().json()["status"] == "unknown"
    assert client.get(receipt, headers=headers["a"]).json() == {"id": ident, "status": "unknown"}
    listed = client.get(PATH + "/page", headers=headers["o"]).json()["requests"][0]
    assert listed["reconcile_after"] == listed["reserved"] + 60
    assert "message" not in listed
    assert client.post(PATH + "/" + ident + "/confirmed", headers=headers["o"]).status_code == 409
    with service.transaction() as db:
        db.execute("UPDATE deliveries SET reserved=reserved-61 WHERE id=?", (ident,))
    assert (
        client.post(PATH + "/" + ident + "/confirmed", headers=headers["o"]).json()["status"]
        == "confirmed"
    )
    assert client.get(receipt, headers=headers["a"]).json() == {"id": ident, "status": "confirmed"}
