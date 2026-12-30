"""Single-workspace cloud service. Human and device authentication are separate."""

import hashlib
import os
import secrets
import time
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .auth import install_auth
from .gateway import Gateway
from .hybrid import DEFAULT_CLOUD_EVENT_LIMIT, database, retention_limit
from .samples import invalid_request, response_policy, samples
from .workspace import router, sandbox

ROOT = Path(__file__).parent


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class Pair(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=20, max_length=100)
    name: str = Field(pattern=r"^[\w .-]{1,48}$")


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    event: str = Field(pattern="^[a-f0-9]{32}$")
    status: Literal[
        "allowed", "blocked", "pending", "denied", "approved", "revision", "expired", "revoked"
    ]
    occurred: int = Field(ge=0, le=253402300799)


class Batch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    events: list[Event] = Field(max_length=100)


def create_app():
    if os.getenv("AGENTSHIELD_AUTH") != "on":
        raise RuntimeError(
            "Cloud requires AGENTSHIELD_AUTH=on and distinct operator and viewer keys"
        )
    preview = os.getenv("AGENTSHIELD_LOOPBACK_PREVIEW") == "1"
    data = Path(os.getenv("AGENTSHIELD_CLOUD_DATA", Path.home() / ".agentshield-cloud"))
    data.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = data / "devices.sqlite3"
    path.touch(mode=0o600, exist_ok=True)
    event_limit = retention_limit("AGENTSHIELD_CLOUD_EVENT_LIMIT", DEFAULT_CLOUD_EVENT_LIMIT, 100)
    with database(path) as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS codes(hash TEXT PRIMARY KEY,expires INTEGER);
        CREATE TABLE IF NOT EXISTS devices(id TEXT PRIMARY KEY, name TEXT, hash TEXT UNIQUE, seen INTEGER);
        CREATE TABLE IF NOT EXISTS events(device TEXT,event TEXT,status TEXT,occurred INTEGER,
            PRIMARY KEY(device,event));
        CREATE INDEX IF NOT EXISTS recent_events ON events(device,occurred DESC);
        """)
        # Migrate old databases to the documented per-device metadata retention limit.
        db.execute(
            """DELETE FROM events WHERE rowid IN (
            SELECT event_row FROM (SELECT rowid AS event_row,
            row_number() OVER (PARTITION BY device ORDER BY rowid DESC) AS position FROM events)
            WHERE position>?)""",
            (event_limit,),
        )

    options = dict(docs_url=None, redoc_url=None, openapi_url=None)
    app = FastAPI(**options)
    web = FastAPI(**options)
    web.state.cloud = True
    install_auth(web, loopback_preview=preview)
    web.add_exception_handler(RequestValidationError, invalid_request)
    web.dependency_overrides[sandbox] = lambda: Gateway(data / "workspace.sqlite3")
    web.include_router(samples)
    web.include_router(router)
    app.middleware("http")(response_policy)

    @app.middleware("http")
    async def guard(request, call_next):
        if preview and (not request.client or request.client.host != "127.0.0.1"):
            return JSONResponse({}, 403)
        if request.url.path.startswith("/device/"):
            length = request.headers.get("content-length", "")
            if not length.isdecimal() or len(length) > 5 or int(length) > 32768:
                return JSONResponse({}, 413)
            if not preview and request.url.scheme != "https":
                return JSONResponse({}, 403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_device(request, exc):
        return JSONResponse({"detail": "Invalid device message"}, 422)

    @web.post("/connection/code")
    def issue():
        code = secrets.token_urlsafe(18)
        with database(path) as db:
            db.execute("DELETE FROM codes")
            db.execute("INSERT INTO codes VALUES(?,?)", (digest(code), int(time.time()) + 300))
        return {"code": code}

    @app.post("/device/pair")
    def pair(body: Pair):
        token = secrets.token_urlsafe(32)
        with database(path) as db:
            if not db.execute(
                "DELETE FROM codes WHERE hash=? AND expires>?",
                (digest(body.code), int(time.time())),
            ).rowcount:
                raise HTTPException(401, "Invalid or expired code")
            db.execute(
                "INSERT INTO devices VALUES(?,?,?,?)",
                (secrets.token_hex(16), body.name, digest(token), int(time.time())),
            )
        return {"token": token}

    @app.post("/device/sync")
    def sync(body: Batch, request: Request):
        auth = request.headers.get("authorization", "")
        if not auth.startswith("Bearer "):
            raise HTTPException(401, "Device required")
        now = int(time.time())
        with database(path) as db:
            device = db.execute(
                "UPDATE devices SET seen=? WHERE hash=? RETURNING id", (now, digest(auth[7:]))
            ).fetchone()
            if not device:
                raise HTTPException(401, "Unknown device")
            db.executemany(
                "INSERT OR IGNORE INTO events VALUES(?,?,?,?)",
                [(device[0], e.event, e.status, e.occurred) for e in body.events],
            )
            db.execute(
                """DELETE FROM events WHERE device=? AND rowid <= (
                SELECT rowid FROM events WHERE device=? ORDER BY rowid DESC LIMIT 1 OFFSET ?)""",
                (device[0], device[0], event_limit),
            )
        return {"accepted": len(body.events)}

    @web.get("/connection")
    def list_devices(request: Request):
        with database(path) as db:
            devices = [
                dict(d)
                for d in db.execute("""SELECT id,name,seen,
                    (SELECT count(*) FROM events WHERE device=devices.id) AS retained
                    FROM devices ORDER BY seen DESC""")
            ]
            for d in devices:
                d["events"] = [
                    dict(row)
                    for row in db.execute(
                        "SELECT status,occurred FROM events WHERE device=? ORDER BY occurred DESC,rowid DESC LIMIT 10",
                        (d["id"],),
                    )
                ]
        return {
            "host": "cloud",
            "mode": "cloud",
            "role": request.state.role,
            "devices": devices,
            "preview": preview,
            "retention_limit": event_limit,
        }

    @web.post("/connection/revoke/{ident}")
    def revoke(ident: str):
        with database(path) as db:
            db.execute("DELETE FROM devices WHERE id=?", (ident,))
            db.execute("DELETE FROM events WHERE device=?", (ident,))
        return {"revoked": True}

    @web.get("/outbox/enabled")
    def disabled():
        return {"enabled": False}

    def shared(request: Request):
        return FileResponse(ROOT / "site" / request.url.path.rsplit("/", 1)[-1])

    for file in (
        "style.css",
        "reports.js",
        "replay.js",
        "replay.css",
        "objects.png",
        "inter.woff2",
        "normal.woff2",
    ):
        web.add_api_route("/" + file, shared, methods=["GET", "HEAD"])
    web.mount("/", StaticFiles(directory=ROOT / "dashboard", html=True))
    app.mount("/", web)
    return app
