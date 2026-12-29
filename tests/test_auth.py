import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from agentshield.auth import install_auth

ORIGIN = "https://shield.example"
VIEWER = "v" * 40
OPERATOR = "o" * 40


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("AGENTSHIELD_AUTH", "on")
    monkeypatch.setenv("AGENTSHIELD_AUTH_ORIGIN", ORIGIN)
    monkeypatch.setenv("AGENTSHIELD_VIEWER_KEY", VIEWER)
    monkeypatch.setenv("AGENTSHIELD_OPERATOR_KEY", OPERATOR)
    app = FastAPI()

    @app.get("/workspace")
    def read(request: Request):
        return {"role": request.state.role, "authenticated": request.state.authenticated}

    @app.post("/operations")
    def mutate():
        return {"ok": True}

    install_auth(app)
    return TestClient(app, base_url=ORIGIN, follow_redirects=False)


def login(client, key):
    return client.post("/auth/login", data={"key": key}, headers={"Origin": ORIGIN})


def test_authentication_roles_and_logout(client):
    assert client.get("/workspace").status_code == 401
    assert login(client, "wrong").status_code == 401
    response = login(client, VIEWER)
    assert response.status_code == 303
    assert "Secure" in response.headers["set-cookie"]
    assert "HttpOnly" in response.headers["set-cookie"]
    assert client.get("/workspace").json() == {"role": "viewer", "authenticated": True}
    assert client.post("/operations", headers={"Origin": ORIGIN}).status_code == 403
    assert client.post("/auth/logout", headers={"Origin": ORIGIN}).status_code == 303
    assert client.get("/workspace").status_code == 401
    assert login(client, OPERATOR).status_code == 303
    assert client.post("/operations", headers={"Origin": ORIGIN}).status_code == 200
    assert client.post("/operations").status_code == 403
    assert client.post("/operations", headers={"Origin": "https://evil.example"}).status_code == 403


def test_configuration_fails_closed(monkeypatch):
    monkeypatch.setenv("AGENTSHIELD_AUTH", "on")
    monkeypatch.setenv("AGENTSHIELD_AUTH_ORIGIN", "http://example.com")
    with pytest.raises(RuntimeError):
        install_auth(FastAPI())


def test_disabled_by_default(monkeypatch):
    monkeypatch.delenv("AGENTSHIELD_AUTH", raising=False)
    app = FastAPI()
    install_auth(app)
    assert not app.user_middleware


def test_integrated_workspace_roles(monkeypatch, tmp_path):
    from agentshield.gateway import Gateway
    from agentshield.workspace import router, sandbox

    monkeypatch.setenv("AGENTSHIELD_AUTH", "on")
    monkeypatch.setenv("AGENTSHIELD_AUTH_ORIGIN", ORIGIN)
    monkeypatch.setenv("AGENTSHIELD_VIEWER_KEY", VIEWER)
    monkeypatch.setenv("AGENTSHIELD_OPERATOR_KEY", OPERATOR)
    web = FastAPI()
    web.include_router(router)
    web.dependency_overrides[sandbox] = lambda: Gateway(tmp_path / "session.db")
    install_auth(web)
    with TestClient(
        web,
        base_url=ORIGIN,
        follow_redirects=False,
        headers={"Origin": ORIGIN, "X-AgentShield": "sandbox"},
    ) as browser:
        assert browser.get("/workspace/operations").status_code == 401
        login(browser, VIEWER)
        assert browser.get("/workspace/controls").json()["role"] == "viewer"
        assert browser.post("/workspace/analyze").status_code == 403
        login(browser, OPERATOR)
        assert browser.post("/workspace/analyze").is_success
        assert (
            browser.post(
                "/workspace/analyze", headers={"Origin": "https://other.example"}
            ).status_code
            == 403
        )


def test_login_throttle_is_bounded_and_ignores_forwarded_headers(client, monkeypatch):
    from agentshield import auth

    now = [1000.0]
    monkeypatch.setattr(auth.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(auth, "_MAX_LOGIN_ATTEMPTS", 2)
    for address in ("192.0.2.1", "192.0.2.2"):
        assert (
            client.post(
                "/auth/login",
                data={"key": "wrong"},
                headers={"Origin": ORIGIN, "X-Forwarded-For": address},
            ).status_code
            == 401
        )
    assert login(client, VIEWER).status_code == 429
    now[0] += auth._LOGIN_WINDOW
    assert login(client, VIEWER).status_code == 303


def test_idle_and_absolute_session_expiry(client, monkeypatch):
    from agentshield import auth

    now = [1000.0]
    monkeypatch.setattr(auth.time, "monotonic", lambda: now[0])
    assert login(client, VIEWER).status_code == 303
    now[0] += auth._IDLE_TTL - 1
    assert client.get("/workspace").status_code == 200
    now[0] += auth._IDLE_TTL
    assert client.get("/workspace").status_code == 401

    assert login(client, VIEWER).status_code == 303
    for _ in range(auth._TTL // (auth._IDLE_TTL - 1)):
        now[0] += auth._IDLE_TTL - 1
        assert client.get("/workspace").status_code == 200
    now[0] += auth._TTL % (auth._IDLE_TTL - 1)
    assert client.get("/workspace").status_code == 401


def test_session_capacity_allows_replacement_and_recovers(client, monkeypatch):
    from agentshield import auth

    now = [1000.0]
    monkeypatch.setattr(auth.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(auth, "_MAX_SESSIONS", 1)
    assert login(client, VIEWER).status_code == 303
    original_cookie = client.cookies.get(auth._COOKIE)
    client.cookies.clear()
    assert login(client, OPERATOR).status_code == 503
    client.cookies.set(auth._COOKIE, original_cookie, domain="shield.example", path="/")
    assert login(client, OPERATOR).status_code == 303
    client.cookies.clear()
    now[0] += auth._IDLE_TTL
    assert login(client, VIEWER).status_code == 303
