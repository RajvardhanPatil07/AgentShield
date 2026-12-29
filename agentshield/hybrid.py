"""Device-side connection. Only sandbox status changes enter the durable queue."""

import asyncio
import os
import sqlite3
import time
from contextlib import closing, contextmanager
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from .workspace import local_request, sandbox

router = APIRouter(prefix="/connection", dependencies=[Depends(local_request)])
lock = asyncio.Lock()


def endpoint():
    url = os.environ.get("AGENTSHIELD_CLOUD_URL", "").rstrip("/")
    if not url:
        return ""
    parsed = urlsplit(url)
    if (
        not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path
        or parsed.query
        or parsed.fragment
        or "\\" in url
        or not (
            parsed.scheme == "https"
            or (parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"})
        )
    ):
        raise RuntimeError("Set AGENTSHIELD_CLOUD_URL to an HTTPS origin or loopback preview")
    return url


@contextmanager
def database(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.row_factory = sqlite3.Row
        yield db


def initialize(path):
    with database(path) as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS device_link(
            id INTEGER PRIMARY KEY CHECK(id=1), mode TEXT DEFAULT 'local',
            origin TEXT, token TEXT, name TEXT, synced INTEGER, problem TEXT);
        INSERT OR IGNORE INTO device_link(id) VALUES(1);
        CREATE TABLE IF NOT EXISTS sync_events(
            event TEXT PRIMARY KEY, status TEXT NOT NULL, occurred INTEGER NOT NULL);
        """)
        for operation, event in (("insert", "INSERT"), ("change", "UPDATE OF status")):
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS sync_{operation}
                AFTER {event} ON requests
                WHEN (SELECT mode FROM device_link WHERE id=1)='hybrid'
                BEGIN
                    INSERT INTO sync_events VALUES(lower(hex(randomblob(16))), NEW.status, unixepoch());
                END""")


def state(path):
    with database(path) as db:
        return dict(
            db.execute(
                "SELECT *, (SELECT count(*) FROM sync_events) AS pending FROM device_link"
            ).fetchone()
        )


@router.get("")
def status(response: Response, gateway=Depends(sandbox)):
    response.headers["Cache-Control"] = "no-store"
    initialize(gateway.path)
    link = state(gateway.path)
    return {
        "host": "device",
        "url": endpoint(),
        "paired": bool(link["token"]),
        "matches": link["origin"] == endpoint(),
        **{k: link[k] for k in ("name", "mode", "synced", "problem", "pending")},
    }


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["local", "cloud", "hybrid", "forget"]
    code: str = Field(default="", max_length=100)
    name: str = Field(default="My computer", pattern=r"^[\w .-]{1,48}$")


async def exchange(route, data, token=None):
    headers = {"Authorization": "Bearer " + token} if token else {}
    async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
        response = await client.post(endpoint() + "/device/" + route, json=data, headers=headers)
        response.raise_for_status()
        return response.json()


@router.post("")
async def change(body: Change, request: Request, gateway=Depends(sandbox)):
    if getattr(request.state, "role", "local") == "viewer":
        raise HTTPException(403, "Operator required")
    path = gateway.path
    async with lock:
        initialize(path)
        link = state(path)
        url = endpoint()
        if body.mode in ("cloud", "hybrid") and not url:
            raise HTTPException(409, "Configure AGENTSHIELD_CLOUD_URL first.")
        if body.mode == "hybrid":
            if link["problem"] == "revoked":
                raise HTTPException(409, "Disconnect before pairing again.")
            if link["token"] and link["origin"] != url:
                raise HTTPException(409, "Disconnect the previous workspace first.")
            if not link["token"]:
                if not body.code or not body.name.strip():
                    raise HTTPException(422, "Enter a device name and pairing code.")
                try:
                    result = await exchange("pair", {"code": body.code, "name": body.name.strip()})
                    token = result["token"]
                except (httpx.HTTPError, KeyError, ValueError, TypeError):
                    raise HTTPException(
                        409, "Pairing failed. Check the service and request a fresh code."
                    ) from None
                with database(path) as db:
                    db.execute(
                        "UPDATE device_link SET origin=?,token=?,name=?",
                        (url, token, body.name.strip()),
                    )
        with database(path) as db:
            if body.mode == "forget":
                db.execute("DELETE FROM sync_events")
                db.execute("DELETE FROM device_link")
                db.execute("INSERT INTO device_link(id) VALUES(1)")
            else:
                db.execute(
                    "UPDATE device_link SET mode=?, problem=CASE WHEN problem='revoked' THEN problem END",
                    (body.mode,),
                )
    return {"mode": "local" if body.mode == "forget" else body.mode}


async def sync_once(path):
    async with lock:
        link = state(path)
        if link["mode"] != "hybrid" or not link["token"] or link["origin"] != endpoint():
            return
        with database(path) as db:
            events = [
                dict(row)
                for row in db.execute("SELECT * FROM sync_events ORDER BY rowid LIMIT 100")
            ]
        try:
            result = await exchange("sync", {"events": events}, link["token"])
            if result != {"accepted": len(events)}:
                raise ValueError("Incomplete acknowledgement")
        except (httpx.HTTPError, ValueError) as error:
            revoked = isinstance(error, httpx.HTTPStatusError) and error.response.status_code == 401
            with database(path) as db:
                db.execute(
                    "UPDATE device_link SET problem=?", ("revoked" if revoked else "offline",)
                )
                if revoked:
                    db.execute("UPDATE device_link SET mode='local'")
            return
        with database(path) as db:
            db.executemany("DELETE FROM sync_events WHERE event=?", [(e["event"],) for e in events])
            db.execute("UPDATE device_link SET synced=?,problem=NULL", (int(time.time()),))


async def worker(app):
    gateway = app.dependency_overrides.get(sandbox, sandbox)()
    initialize(gateway.path)
    while True:
        try:
            await sync_once(gateway.path)
        except sqlite3.OperationalError:
            pass  # A busy workspace can be retried without dropping the queue.
        await asyncio.sleep(10)
