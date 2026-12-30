"""Receipt and ambiguity regressions for the optional local provider workflow."""

import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from agentshield import review
from agentshield.review_providers import ORIGIN, Providers

ACTION = "/review/action"


@pytest.fixture
def workspace():
    def forbid_network(_):
        raise AssertionError("No external provider requests are allowed in these tests")

    providers = Providers(httpx.MockTransport(forbid_network))
    providers.slack_token = "synthetic-token"
    providers.channel = "C12345678"
    app = review.install_review(FastAPI(), providers)
    with TestClient(
        app, base_url=ORIGIN, headers={"origin": ORIGIN}, client=("127.0.0.1", 3000)
    ) as client:
        assert client.get("/review").status_code == 200
        yield client, providers, app


def draft(client):
    assert client.post(ACTION, json={"action": "example"}).is_success
    result = client.post(ACTION, json={"action": "export", "service": "slack"}).json()
    assert result["delivery"]["status"] == "PENDING"
    assert result["delivery"]["id"] == result["pending"]["receipt_id"]
    return result["pending"]["ticket"], result["delivery"]["id"]


def test_sending_receipt_visible_before_provider_response_and_once_only(workspace, monkeypatch):
    client, providers, app = workspace
    ticket, ident = draft(client)
    started, release = threading.Event(), threading.Event()
    calls = []

    async def deliver(*args):
        calls.append(args[0])
        started.set()
        await asyncio.to_thread(release.wait, 5)
        return True

    monkeypatch.setattr(providers, "deliver", deliver)
    with ThreadPoolExecutor(1) as pool:
        approval = {"action": "approve", "ticket": ticket}
        future = pool.submit(client.post, ACTION, json=approval)
        try:
            assert started.wait(3)
            state = client.get("/review/state").json()
            assert state["pending"] is None and state["busy"] is True
            assert state["delivery"]["status"] == "SENDING"
            assert state["delivery"]["id"] == ident
            receipt = client.get(f"/review/receipt/{ident}").json()
            assert set(receipt) == {"id", "service", "status", "time"}
            assert "synthetic-token" not in str(receipt) and receipt == state["delivery"]
            assert client.post(ACTION, json=approval).status_code == 409
            assert (
                client.post(ACTION, json={"action": "export", "service": "slack"}).status_code
                == 409
            )
            assert client.post(ACTION, json={"action": "disconnect"}).status_code == 409
            # Another local session cannot read an arbitrary receipt ID.
            other = TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 3001))
            assert other.get("/review").is_success
            assert other.get(f"/review/receipt/{ident}").status_code == 404
        finally:
            release.set()
        response = future.result(timeout=5).json()
    assert response["delivery"]["id"] == ident and response["delivery"]["status"] == "ACCEPTED"
    assert response["busy"] is False
    assert client.get(f"/review/receipt/{ident}").json()["status"] == "ACCEPTED"
    assert client.post(ACTION, json=approval).status_code == 409
    assert calls == ["slack"]


def test_absolute_timeout_retains_unknown_receipt_and_requires_acknowledgment(
    workspace, monkeypatch
):
    client, providers, _ = workspace
    ticket, ident = draft(client)
    calls = []
    cancelled = threading.Event()

    async def indefinite(*_):
        calls.append(1)
        try:
            await asyncio.sleep(120)
        finally:
            cancelled.set()

    monkeypatch.setattr(providers, "deliver", indefinite)
    monkeypatch.setattr(review, "DELIVERY_TIMEOUT_SECONDS", 0.03)
    result = client.post(ACTION, json={"action": "approve", "ticket": ticket}).json()
    assert cancelled.is_set() and len(calls) == 1
    assert result["delivery"]["id"] == ident and result["delivery"]["status"] == "UNKNOWN"
    assert not result["busy"] and result["pending"] is None
    assert client.post(ACTION, json={"action": "approve", "ticket": ticket}).status_code == 409
    assert client.post(ACTION, json={"action": "export", "service": "slack"}).status_code == 409
    assert (
        client.post(ACTION, json={"action": "acknowledge", "receipt": "wrong"}).status_code == 409
    )
    refreshed = client.get("/review/state").json()
    assert refreshed["delivery"] == result["delivery"]
    acknowledged = client.post(ACTION, json={"action": "acknowledge", "receipt": ident}).json()
    assert acknowledged["delivery"]["status"] == "ACKNOWLEDGED_UNKNOWN"
    assert acknowledged["delivery"]["id"] == ident and len(calls) == 1
    new = client.post(ACTION, json={"action": "export", "service": "slack"}).json()
    assert new["delivery"]["status"] == "PENDING" and new["delivery"]["id"] != ident
    assert (
        client.post(ACTION, json={"action": "deny", "ticket": new["pending"]["ticket"]}).json()[
            "delivery"
        ]["status"]
        == "DENIED"
    )
    assert len(calls) == 1


def test_expiring_session_cannot_dispatch_still_live_ticket(workspace, monkeypatch):
    client, providers, _ = workspace
    clock = [time.monotonic() + review.SESSION_LIFETIME - 40]
    monkeypatch.setattr(review, "time", SimpleNamespace(monotonic=lambda: clock[0], time=time.time))
    ticket, ident = draft(client)
    calls = []

    async def deliver(*_):
        calls.append(1)
        return True

    monkeypatch.setattr(providers, "deliver", deliver)
    clock[0] += 25
    result = client.post(ACTION, json={"action": "approve", "ticket": ticket}).json()
    assert result["delivery"]["id"] == ident and result["delivery"]["status"] == "EXPIRED"
    assert result["pending"] is None and not calls
    assert client.get(f"/review/receipt/{ident}").json()["status"] == "EXPIRED"
    assert client.post(ACTION, json={"action": "export", "service": "slack"}).status_code == 409
