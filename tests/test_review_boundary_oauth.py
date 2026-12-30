"""Exercise local peer checks and malformed provider callbacks without network calls."""

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from agentshield import webapp
from agentshield.review import install_review
from agentshield.review_providers import AUTH_URL, ORIGIN, SCOPES, SLACK, Providers

GOOGLE = "https://oauth2.googleapis.com/token"
IDENTITY = "https://openidconnect.googleapis.com/v1/userinfo"
LOCAL = ("127.0.0.1", 5000)
REMOTE = ("192.0.2.25", 5000)
VALID_TOKEN = {"access_token": "synthetic-key", "scope": SCOPES["gmail"], "expires_in": 3600}
VALID_IDENTITY = {"email": "owner@example.test", "email_verified": True, "sub": "one"}


def provider(handler, direct=True):
    instance = Providers(httpx.MockTransport(handler))
    instance.client_id = "fake-client" if direct else None
    instance.secret = "fake-secret" if direct else None
    instance.slack_token = "fake-slack"
    instance.channel = "C12345678"
    return instance


def review_client(handler, direct=True, peer=LOCAL):
    return TestClient(
        install_review(FastAPI(), provider(handler, direct)),
        base_url=ORIGIN,
        headers={"origin": ORIGIN},
        client=peer,
    )


def begin(client, direct=True):
    assert client.get("/review").status_code == 200
    response = client.post("/review/action", json={"action": "connect"})
    assert response.status_code == 200, response.text
    params = parse_qs(urlsplit(response.json()["url"]).query)
    if direct:
        return {"state": params["state"][0], "code": "synthetic-code"}
    return {"code": "synthetic-code"}


def test_forged_loopback_headers_never_authorize_remote_peer():
    headers = {
        "Host": "127.0.0.1:18791",
        "Origin": ORIGIN,
        "X-AgentShield": "local",
        "X-Forwarded-For": "127.0.0.1",
        "Forwarded": "for=127.0.0.1",
    }
    remote = TestClient(webapp.app, base_url=ORIGIN, client=REMOTE, headers=headers)
    for path in ("/", "/api/health", "/api/setup", "/review", "/account"):
        assert remote.get(path).status_code == 403
    assert remote.post("/api/run", json={}).status_code == 403
    with review_client(lambda _: pytest.fail("No provider call"), peer=REMOTE) as standalone:
        for path in ("/review", "/review/state", "/review/assets/app.js", "/account"):
            assert standalone.get(path, headers=headers).status_code == 403
        assert (
            standalone.post(
                "/review/action", headers=headers, json={"action": "example"}
            ).status_code
            == 403
        )
    loopback = TestClient(webapp.app, base_url=ORIGIN, client=("::1", 5000))
    assert loopback.get("/api/health").status_code == 200


@pytest.mark.parametrize(
    "token_result, identity_result, direct",
    [
        ([], VALID_IDENTITY, True),
        ({**VALID_TOKEN, "scope": None}, VALID_IDENTITY, True),
        ({**VALID_TOKEN, "scope": [SCOPES["gmail"]]}, VALID_IDENTITY, True),
        ({**VALID_TOKEN, "access_token": "unsafe\r\nheader"}, VALID_IDENTITY, True),
        ({**VALID_TOKEN, "access_token": []}, VALID_IDENTITY, True),
        ({**VALID_TOKEN, "expires_in": True}, VALID_IDENTITY, True),
        ({**VALID_TOKEN, "expires_in": 10**100}, VALID_IDENTITY, True),
        ({**VALID_TOKEN, "expires_in": -1}, VALID_IDENTITY, True),
        ({**VALID_TOKEN, "expires_in": 1.5}, VALID_IDENTITY, True),
        (VALID_TOKEN, [], True),
        (VALID_TOKEN, {**VALID_IDENTITY, "email": []}, True),
        (VALID_TOKEN, {**VALID_IDENTITY, "sub": None}, True),
        (VALID_TOKEN, {**VALID_IDENTITY, "sub": ""}, True),
        (VALID_TOKEN, {**VALID_IDENTITY, "email_verified": "true"}, True),
        ({"provider_token": "", "expires_in": 3600}, VALID_IDENTITY, False),
        ({"provider_token": "synthetic-key", "expires_in": "3600"}, VALID_IDENTITY, False),
    ],
)
def test_malformed_oauth_shapes_consume_flow_without_account(token_result, identity_result, direct):
    calls = []

    def handler(request):
        url = str(request.url)
        calls.append(url)
        if url in (GOOGLE, AUTH_URL + "/token?grant_type=pkce"):
            return httpx.Response(200, json=token_result)
        assert url == IDENTITY
        return httpx.Response(200, json=identity_result)

    with review_client(handler, direct) as client:
        callback = begin(client, direct)
        result = client.get("/account", params=callback, follow_redirects=False)
        assert result.status_code == 303 and result.headers["location"] == "/review"
        result = client.get("/review/state").json()
        assert result["accounts"] == {}
        assert result["report"]["events"][-1]["outcome"] == "FAILED"
        assert "synthetic-key" not in str(result)
        assert client.get("/account", params=callback, follow_redirects=False).status_code == 400
        assert 1 <= len(calls) <= 2


def test_malformed_callback_parameters_and_denied_consent_never_exchange():
    with review_client(
        lambda _: pytest.fail("Malformed callbacks must not call providers")
    ) as client:
        callback = begin(client)
        duplicate = [
            ("state", callback["state"]),
            ("state", callback["state"]),
            ("code", callback["code"]),
        ]
        assert client.get("/account", params=duplicate).status_code == 400
        assert (
            client.get("/account", params={"state": "wrong", "code": "malformed"}).status_code
            == 400
        )
        # A legitimate single-use error callback returns to a sanitized workspace.
        denied = client.get(
            "/account",
            params={
                "state": callback["state"],
                "error": "access_denied",
                "error_description": "provider private details",
            },
            follow_redirects=False,
        )
        assert denied.status_code == 303 and denied.headers["location"] == "/review"
        assert "provider private details" not in client.get("/review/state").text
        assert client.get("/account", params=callback).status_code == 400
        callback = begin(client)
        duplicates = [("state", callback["state"]), ("code", "one"), ("code", "two")]
        assert client.get("/account", params=duplicates).status_code == 400
        assert client.get("/account", params=callback).status_code == 400


def test_callback_blocks_concurrent_flow_and_session_actions_until_exchange_finishes():
    entered, release = threading.Event(), threading.Event()

    async def handler(request):
        if str(request.url) == GOOGLE:
            entered.set()
            assert await asyncio.to_thread(release.wait, 5)
            return httpx.Response(200, json=VALID_TOKEN)
        assert str(request.url) == IDENTITY
        return httpx.Response(200, json=VALID_IDENTITY)

    with review_client(handler) as client, ThreadPoolExecutor(1) as pool:
        callback = begin(client)
        future = pool.submit(client.get, "/account", params=callback, follow_redirects=False)
        try:
            assert entered.wait(5)
            assert client.post("/review/action", json={"action": "disconnect"}).status_code == 409
            assert client.post("/review/action", json={"action": "connect"}).status_code == 409
            assert client.get("/account", params=callback).status_code == 400
        finally:
            release.set()
        assert future.result(timeout=5).status_code == 303
        assert client.get("/review/state").json()["accounts"] == {"gmail": "owner@example.test"}


@pytest.mark.parametrize(
    "ack",
    [
        [],
        {"ok": True},
        {"ok": True, "channel": "C12345678"},
        {"ok": True, "channel": "C99999999", "ts": "123.001"},
        {"ok": "true", "channel": "C12345678", "ts": "123.001"},
        {"ok": True, "channel": "C12345678", "ts": 123},
    ],
)
def test_malformed_slack_ack_is_unknown_and_cannot_replay(ack):
    calls = []

    def handler(request):
        assert str(request.url) == SLACK
        calls.append(request)
        return httpx.Response(200, json=ack)

    with review_client(handler) as client:
        assert client.get("/review").status_code == 200
        assert client.post("/review/action", json={"action": "example"}).status_code == 200
        result = client.post("/review/action", json={"action": "export", "service": "slack"}).json()
        approval = {"action": "approve", "ticket": result["pending"]["ticket"]}
        response = client.post("/review/action", json=approval)
        assert response.status_code == 200
        assert response.json()["report"]["events"][-1]["outcome"] == "UNKNOWN"
        assert client.post("/review/action", json=approval).status_code == 409
        assert len(calls) == 1
