"""Optional, process-local authentication for deployments behind HTTPS."""

import hmac
import os
import secrets
import time
from collections import deque
from urllib.parse import parse_qs, urlsplit

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.middleware.base import BaseHTTPMiddleware

_COOKIE = "__Host-agentshield"
_TTL = 8 * 60 * 60
_IDLE_TTL = 30 * 60
_MAX_SESSIONS = 1024
_LOGIN_WINDOW = 60
_MAX_LOGIN_ATTEMPTS = 10


def install_auth(app, *, loopback_preview=False):
    """Install authentication when AGENTSHIELD_AUTH is explicitly enabled."""
    enabled = os.getenv("AGENTSHIELD_AUTH", "off")
    if enabled == "off":
        return
    if enabled != "on":
        raise RuntimeError("AGENTSHIELD_AUTH must be 'on' or 'off'")
    origin = os.getenv("AGENTSHIELD_AUTH_ORIGIN", "")
    parsed = urlsplit(origin)
    preview = loopback_preview and origin == "http://127.0.0.1:8049"
    cookie = "agentshield-preview" if preview else _COOKIE
    if (
        (parsed.scheme != "https" and not preview)
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path
        or parsed.query
        or parsed.fragment
        or origin.endswith("/")
    ):
        raise RuntimeError("AGENTSHIELD_AUTH_ORIGIN must be an HTTPS origin without a path")
    viewer = os.getenv("AGENTSHIELD_VIEWER_KEY", "")
    operator = os.getenv("AGENTSHIELD_OPERATOR_KEY", "")
    if (
        len(viewer) < 32
        or len(operator) < 32
        or not viewer.isascii()
        or not operator.isascii()
        or hmac.compare_digest(viewer, operator)
    ):
        raise RuntimeError(
            "Set distinct, randomly generated viewer and operator keys of at least 32 ASCII characters"
        )
    sessions = {}
    login_attempts = deque()

    class AuthMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request: Request, call_next):
            path = request.url.path
            if preview and (not request.client or request.client.host != "127.0.0.1"):
                return JSONResponse({"detail": "Local preview only"}, status_code=403)
            if (
                request.url.scheme != parsed.scheme
                or request.headers.get("host", "") != parsed.netloc
            ):
                return JSONResponse({"detail": "HTTPS origin required"}, status_code=403)
            if request.method not in {"GET", "HEAD", "OPTIONS"}:
                if request.headers.get("origin") != origin:
                    return JSONResponse({"detail": "Invalid origin"}, status_code=403)
            now = time.monotonic()
            for token, (_, expires, last_active) in list(sessions.items()):
                if expires <= now or last_active + _IDLE_TTL <= now:
                    sessions.pop(token, None)
            token = request.cookies.get(cookie, "")
            session = sessions.get(token)
            if path == "/auth/login" and request.method == "GET":
                return HTMLResponse(
                    _login_page(),
                    headers={
                        "Cache-Control": "no-store",
                        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
                    },
                )
            if path == "/auth/login" and request.method == "POST":
                while login_attempts and login_attempts[0] <= now - _LOGIN_WINDOW:
                    login_attempts.popleft()
                if len(login_attempts) >= _MAX_LOGIN_ATTEMPTS:
                    return JSONResponse(
                        {"detail": "Too many login attempts"},
                        status_code=429,
                        headers={"Cache-Control": "no-store", "Retry-After": str(_LOGIN_WINDOW)},
                    )
                login_attempts.append(now)
                if (
                    request.headers.get("content-type", "").split(";")[0]
                    != "application/x-www-form-urlencoded"
                ):
                    return JSONResponse({"detail": "Invalid request"}, status_code=400)
                body = await request.body()
                if len(body) > 4096:
                    return JSONResponse({"detail": "Invalid request"}, status_code=400)
                key = parse_qs(body.decode("utf-8", errors="replace")).get("key", [""])[0]
                # Compare both keys regardless of which matches.
                is_viewer = hmac.compare_digest(key.encode(), viewer.encode())
                is_operator = hmac.compare_digest(key.encode(), operator.encode())
                if not (is_viewer or is_operator):
                    return HTMLResponse(
                        _login_page("Invalid access key."),
                        status_code=401,
                        headers={"Cache-Control": "no-store"},
                    )
                if token not in sessions and len(sessions) >= _MAX_SESSIONS:
                    return JSONResponse(
                        {"detail": "Session capacity reached"},
                        status_code=503,
                        headers={"Cache-Control": "no-store"},
                    )
                sessions.pop(token, None)
                token = secrets.token_urlsafe(32)
                sessions[token] = ("operator" if is_operator else "viewer", now + _TTL, now)
                response = RedirectResponse(
                    "/", status_code=303, headers={"Cache-Control": "no-store"}
                )
                response.set_cookie(
                    cookie,
                    token,
                    max_age=_TTL,
                    secure=not preview,
                    httponly=True,
                    samesite="strict",
                    path="/",
                )
                return response
            if not session:
                if request.method in {"GET", "HEAD"} and "text/html" in request.headers.get(
                    "accept", ""
                ):
                    return RedirectResponse("/auth/login", status_code=303)
                return JSONResponse(
                    {"detail": "Authentication required"},
                    status_code=401,
                    headers={"Cache-Control": "no-store"},
                )
            sessions[token] = (session[0], session[1], now)
            if path == "/auth/logout" and request.method == "POST":
                sessions.pop(token, None)
                response = RedirectResponse(
                    "/auth/login", status_code=303, headers={"Cache-Control": "no-store"}
                )
                response.delete_cookie(
                    cookie, path="/", secure=not preview, httponly=True, samesite="strict"
                )
                return response
            if path == "/auth/logout" and request.method == "GET":
                return HTMLResponse(
                    '<form method="post"><button>Sign out</button></form>',
                    headers={
                        "Cache-Control": "no-store",
                        "Content-Security-Policy": "default-src 'none'; form-action 'self'; frame-ancestors 'none'",
                    },
                )
            if request.method not in {"GET", "HEAD", "OPTIONS"} and session[0] != "operator":
                return JSONResponse({"detail": "Operator role required"}, status_code=403)
            request.state.authenticated = True
            request.state.role = session[0]
            response = await call_next(request)
            response.headers["Cache-Control"] = "no-store"
            return response

    app.add_middleware(AuthMiddleware)


def _login_page(error=""):
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Sign in · AgentShield</title><style>body{{margin:0;background:#09090a;color:#eef5f1;font:16px system-ui;display:grid;place-items:center;min-height:100vh}}main{{width:min(380px,80vw);padding:40px;background:#101012;border:1px solid #2c2c31;border-radius:18px}}p{{color:#a9a9b4;line-height:1.5}}label{{display:block;margin:28px 0 8px}}input,button{{box-sizing:border-box;width:100%;padding:13px;border-radius:8px;font:inherit}}input{{background:#09090a;border:1px solid #39393e;color:white}}button{{margin-top:16px;background:#aeb7ff;color:#10251b;border:0;font-weight:700;cursor:pointer}}</style><main><small>AGENTSHIELD</small><h1>Welcome back</h1><p>Enter your access key to open your workspace.</p><form method="post"><label for="key">Access key</label><input id="key" name="key" type="password" autocomplete="current-password" required autofocus><button>Sign in</button></form><p role="alert">{error}</p></main></html>"""
