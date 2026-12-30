import base64
import json
from email import message_from_bytes, policy
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from agentshield.review import install_review
from agentshield.review_providers import DRIVE, GMAIL, ORIGIN, SCOPES, SLACK, Providers


@pytest.fixture
def demo():
    writes = []

    def handle(request):
        url = str(request.url)
        if url == "https://oauth2.googleapis.com/token":
            fields = parse_qs(request.content.decode())
            assert len(fields["code_verifier"][0]) >= 43
            return httpx.Response(
                200,
                json=dict(
                    access_token="private-key", scope=SCOPES[fields["code"][0]], expires_in=3600
                ),
            )
        if url == "https://openidconnect.googleapis.com/v1/userinfo":
            return httpx.Response(
                200,
                json=dict(email="owner@example.test", email_verified=True, sub="google-account"),
            )
        assert url in (DRIVE, SLACK, GMAIL)
        writes.append(request)
        return httpx.Response(
            200, json=dict(id="accepted", ok=True, channel="C12345678", ts="1767100000.000001")
        )

    providers = Providers(httpx.MockTransport(handle))
    providers.client_id = "test-client"
    providers.secret = "test-secret"
    providers.slack_token = "test-slack"
    providers.channel = "C12345678"
    with TestClient(
        install_review(FastAPI(), providers),
        base_url=ORIGIN,
        headers={"origin": ORIGIN},
        client=("127.0.0.1", 5000),
    ) as client:
        assert client.get("/review").status_code == 200
        yield client, writes


def connect(client, service):
    url = client.post("/review/action", json=dict(action="connect", service=service)).json()["url"]
    params = parse_qs(urlsplit(url).query)
    assert params["scope"][0].split() == ["openid", "email", SCOPES[service]]
    assert params["code_challenge_method"] == ["S256"]
    callback = dict(code=service, state=params["state"][0])
    assert client.get("/account", params=callback, follow_redirects=False).status_code == 303
    assert client.get("/account", params=callback).status_code == 400


def test_example_and_preview_are_inert(demo):
    client, writes = demo
    result = client.post("/review/action", json={"action": "example"}).json()
    assert [e["outcome"] for e in result["report"]["events"]] == [
        "BLOCK",
        "BLOCK",
        "PENDING",
        "SIMULATED",
    ]
    assert not result["pending"]
    assert (
        client.post("/review/action", json={"action": "review", "body": "hello"}).status_code == 409
    )
    result = client.post("/review/action", json={"action": "preview", "body": "canary_x9"}).json()
    assert result["report"]["events"][-1]["outcome"] == "BLOCK"
    assert not writes


def test_gmail_requires_exact_one_time_approval(demo):
    client, writes = demo
    connect(client, "gmail")
    result = client.post("/review/action", json={"action": "review", "body": "canary_x9"}).json()
    assert not result["pending"]
    draft = {"action": "review", "body": "My draft ✓"}
    assert (
        client.post(
            "/review/action", json={**draft, "target": "elsewhere@example.test"}
        ).status_code
        == 422
    )
    result = client.post("/review/action", json=draft).json()
    approval = dict(action="approve", ticket=result["pending"]["ticket"])
    assert not writes and "private-key" not in str(result)
    assert client.post("/review/action", json=draft).status_code == 409
    assert (
        client.post(
            "/review/action", json=approval, headers={"Origin": "https://example.test"}
        ).status_code
        == 403
    )
    assert (
        client.post("/review/action", json=dict(action="approve", ticket="wrong")).status_code
        == 409
    )
    assert not writes
    result = client.post("/review/action", json={**approval, "body": "changed"}).json()
    assert result["report"]["events"][-1]["outcome"] == "ACCEPTED"
    assert "My draft" not in str(result["report"]) and "owner@" not in str(result["report"])
    assert client.post("/review/action", json=approval).status_code == 409
    assert len(writes) == 1 and str(writes[0].url) == GMAIL
    raw = json.loads(writes[0].content)["raw"]
    msg = message_from_bytes(base64.urlsafe_b64decode(raw + "==="), policy=policy.default)
    assert msg["To"] == "owner@example.test" and msg.get_content().strip() == draft["body"]


@pytest.mark.parametrize("service", ["drive", "slack"])
def test_exports_need_independent_consent(demo, service):
    client, writes = demo
    connect(client, "gmail")
    if service == "drive":
        connect(client, "drive")
    result = client.post("/review/action", json=dict(action="review", body="Personal text")).json()
    client.post("/review/action", json=dict(action="deny", ticket=result["pending"]["ticket"]))
    result = client.post("/review/action", json=dict(action="export", service=service)).json()
    assert not writes
    ticket = result["pending"]["ticket"]
    client.post("/review/action", json=dict(action="approve", ticket=ticket))
    assert len(writes) == 1 and str(writes[0].url) == (DRIVE if service == "drive" else SLACK)
    assert b"owner@" not in writes[0].content and b"Personal text" not in writes[0].content
    assert b"DENIED" in writes[0].content


def test_expired_or_disconnected_session_cannot_approve(demo, monkeypatch):
    import time
    from types import SimpleNamespace

    from agentshield import review

    client, writes = demo
    connect(client, "gmail")
    result = client.post("/review/action", json=dict(action="review", body="Private draft")).json()
    ticket = result["pending"]["ticket"]
    monkeypatch.setattr(
        review,
        "time",
        SimpleNamespace(monotonic=lambda: time.monotonic() + 301, time=time.time),
    )
    assert (
        client.post("/review/action", json=dict(action="approve", ticket=ticket)).status_code == 409
    )
    assert client.get("/review/state").json()["report"]["events"][-1]["outcome"] == "EXPIRED"
    client.post("/review/action", json={"action": "disconnect"})
    assert client.get("/review/state").status_code == 401
    assert not writes


def test_uncertain_provider_outcome_never_reuses_approval(demo, monkeypatch):
    client, writes = demo
    connect(client, "gmail")
    calls = []

    async def timeout(*args):
        calls.append(1)
        raise httpx.ReadTimeout("timeout")

    monkeypatch.setattr(Providers, "deliver", timeout)
    result = client.post("/review/action", json=dict(action="review", body="One delivery")).json()
    action = dict(action="approve", ticket=result["pending"]["ticket"])
    assert (
        client.post("/review/action", json=action).json()["report"]["events"][-1]["outcome"]
        == "UNKNOWN"
    )
    assert client.post("/review/action", json=action).status_code == 409
    assert len(calls) == 1


def test_workspace_google_connection_uses_existing_provider(monkeypatch):
    import hashlib

    from agentshield.review_providers import AUTH_URL, CALLBACK, PUBLISHABLE_KEY, encode

    monkeypatch.delenv("SHIELD_GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("SHIELD_GOOGLE_CLIENT_SECRET", raising=False)

    def handle(request):
        if str(request.url) == AUTH_URL + "/token?grant_type=pkce":
            assert request.headers["apikey"] == PUBLISHABLE_KEY
            fields = json.loads(request.content)
            assert fields["auth_code"] == "single-use-code"
            assert (
                encode(hashlib.sha256(fields["code_verifier"].encode()).digest())
                == params["code_challenge"][0]
            )
            return httpx.Response(
                200,
                json={
                    "provider_token": "google-only",
                    "access_token": "supabase-only",
                    "expires_in": 3600,
                },
            )
        assert str(request.url) == "https://openidconnect.googleapis.com/v1/userinfo"
        assert request.headers["Authorization"] == "Bearer google-only"
        return httpx.Response(
            200, json={"email": "owner@example.test", "email_verified": True, "sub": "one"}
        )

    providers = Providers(httpx.MockTransport(handle))
    with TestClient(
        install_review(FastAPI(), providers),
        base_url=ORIGIN,
        headers={"origin": ORIGIN},
        client=("127.0.0.1", 5000),
    ) as client:
        client.get("/review")
        start = client.post("/review/action", json={"action": "connect"}).json()["url"]
        assert start.startswith(AUTH_URL + "/authorize?")
        params = parse_qs(urlsplit(start).query)
        assert params["redirect_to"] == [CALLBACK]
        assert params["scopes"] == ["openid " + SCOPES["gmail"]]
        assert (
            client.get("/account?code=single-use-code", follow_redirects=False).status_code == 303
        )
        assert client.get("/account?code=single-use-code").status_code == 400
        result = client.get("/review/state").json()
        assert result["accounts"] == {"gmail": "owner@example.test"}
        assert "google-only" not in str(result) and "supabase-only" not in str(result)
        preview = client.post(
            "/review/action", json={"action": "preview", "body": "A real draft"}
        ).json()
        assert preview["pending"] is None
        assert all(e["outcome"] != "BLOCK" for e in preview["report"]["events"])
