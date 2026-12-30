from types import SimpleNamespace

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from agentshield import review
from agentshield.review_providers import ORIGIN, Providers


def test_review_history_reports_truncation_and_resets():
    providers = Providers(httpx.MockTransport(lambda _: httpx.Response(500)))
    with TestClient(
        review.install_review(FastAPI(), providers),
        base_url=ORIGIN,
        headers={"origin": ORIGIN},
        client=("127.0.0.1", 50000),
    ) as client:
        assert client.get("/review").status_code == 200
        for _ in range(12):
            response = client.post("/review/action", json={"action": "example"})
            assert response.status_code == 200
        report = response.json()["report"]
        assert report["total_events"] == 48
        assert report["retained_events"] == 30
        assert report["omitted_events"] == 18
        assert [event["sequence"] for event in report["events"]] == list(range(19, 49))
        report = client.post("/review/action", json={"action": "clear"}).json()["report"]
        assert report["total_events"] == report["retained_events"] == report["omitted_events"] == 0
        assert report["events"] == []
        report = client.post("/review/action", json={"action": "example"}).json()["report"]
        assert report["events"][0]["sequence"] == 1


def test_capacity_reclaims_only_idle_anonymous_sessions(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(review, "time", SimpleNamespace(monotonic=lambda: now[0], time=lambda: 0))
    monkeypatch.setattr(review, "MAX_SESSIONS", 3)
    providers = Providers(httpx.MockTransport(lambda _: httpx.Response(500)))
    providers.client_id = "client"
    providers.secret = "secret"
    with TestClient(
        review.install_review(FastAPI(), providers),
        base_url=ORIGIN,
        headers={"origin": ORIGIN},
        client=("127.0.0.1", 50000),
    ) as client:

        def fresh():
            client.cookies.clear()
            return client.get("/review")

        def select(cookie):
            client.cookies.clear()
            client.cookies.set(review.COOKIE, cookie)

        assert fresh().status_code == 200
        old = client.cookies.get(review.COOKIE)
        now[0] += 1
        assert fresh().status_code == 200
        active = client.cookies.get(review.COOKIE)
        now[0] += 1
        assert fresh().status_code == 200
        oauth = client.cookies.get(review.COOKIE)
        start = client.post("/review/action", json={"action": "connect"})
        assert start.status_code == 200
        assert fresh().status_code == 429
        now[0] += review.ANONYMOUS_IDLE + 1
        select(active)
        assert client.get("/review/state").status_code == 200
        assert fresh().status_code == 200
        replacement = client.cookies.get(review.COOKIE)
        assert replacement not in (old, active, oauth)
        select(old)
        assert client.get("/review/state").status_code == 401
        for cookie in (active, oauth, replacement):
            select(cookie)
            assert client.get("/review/state").status_code == 200


def test_protected_session_not_evictable():
    now = 1000.0
    for state in (
        {"busy": True},
        {"oauth_busy": True},
        {"pending": {"expires": 1050.0}},
        {"oauth": ("nonce", "gmail", "verifier", 1050.0)},
        {"accounts": {"gmail": (object(), 1050.0)}},
        {"delivery": {"status": "UNKNOWN"}},
        {"delivery": {"status": "SENDING"}},
    ):
        session = review.Session(2000.0, last_seen=0, **state)
        assert not session.evictable(now)
    assert review.Session(2000.0, last_seen=0).evictable(now)
