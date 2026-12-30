"""Device-side connection. Only sandbox status changes enter the durable queue."""

import asyncio
import os
import re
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
DEFAULT_QUEUE_LIMIT = 10_000
DEFAULT_CLOUD_EVENT_LIMIT = 1_000


def retention_limit(name, default, minimum):
    """Bound settings to avoid an accidental unbounded queue or partial-batch retention."""
    try:
        value = int(os.environ.get(name, str(default)))
    except ValueError:
        raise RuntimeError(f"Set {name} to an integer between {minimum} and 100000") from None
    if not minimum <= value <= 100_000:
        raise RuntimeError(f"Set {name} to an integer between {minimum} and 100000")
    return value


def valid_pair_token(value):
    # Self-hosted and hosted deployments both issue URL-safe bearer credentials.
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9_-]{32,128}", value))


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
    limit = retention_limit("AGENTSHIELD_SYNC_QUEUE_LIMIT", DEFAULT_QUEUE_LIMIT, 1)
    with database(path) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS device_link(
            id INTEGER PRIMARY KEY CHECK(id=1), mode TEXT DEFAULT 'local',
            origin TEXT, token TEXT, name TEXT, synced INTEGER, problem TEXT,
            queue_limit INTEGER NOT NULL DEFAULT 10000,
            omitted INTEGER NOT NULL DEFAULT 0)""")
        columns = {row["name"] for row in db.execute("PRAGMA table_info(device_link)")}
        if "queue_limit" not in columns:
            db.execute(
                "ALTER TABLE device_link ADD COLUMN queue_limit INTEGER NOT NULL DEFAULT 10000"
            )
        if "omitted" not in columns:
            db.execute("ALTER TABLE device_link ADD COLUMN omitted INTEGER NOT NULL DEFAULT 0")
        db.execute("INSERT OR IGNORE INTO device_link(id) VALUES(1)")
        link = db.execute("SELECT mode,token FROM device_link WHERE id=1").fetchone()
        if (link["mode"] == "hybrid" or link["token"] is not None) and not valid_pair_token(
            link["token"]
        ):
            # Recover broken legacy acknowledgements without forwarding old queued data
            # to a different pairing. The user must explicitly disconnect first.
            db.execute("UPDATE device_link SET mode='local',problem='invalid_pairing' WHERE id=1")
        db.execute("""CREATE TABLE IF NOT EXISTS sync_events(
            event TEXT PRIMARY KEY, status TEXT NOT NULL, occurred INTEGER NOT NULL)""")
        db.execute("UPDATE device_link SET queue_limit=? WHERE queue_limit!=?", (limit, limit))
        # A legacy oversized queue or a lowered limit keeps its oldest events. Never silently
        # discard metadata or block the local security decision to manage cloud storage.
        trimmed = db.execute(
            "DELETE FROM sync_events WHERE rowid IN (SELECT rowid FROM sync_events ORDER BY rowid LIMIT -1 OFFSET ?)",
            (limit,),
        ).rowcount
        if trimmed:
            db.execute("UPDATE device_link SET omitted=omitted+?", (trimmed,))
        for operation, event in (("insert", "INSERT"), ("change", "UPDATE OF status")):
            name = f"sync_{operation}"
            existing = db.execute(
                "SELECT sql FROM sqlite_master WHERE name=? AND type='trigger'", (name,)
            ).fetchone()
            if existing and "queue_limit" in existing[0]:
                continue
            db.execute(f"DROP TRIGGER IF EXISTS {name}")
            changed = "AND NEW.status!=OLD.status" if operation == "change" else ""
            db.execute(f"""CREATE TRIGGER {name}
                AFTER {event} ON requests
                WHEN (SELECT mode FROM device_link WHERE id=1)='hybrid' {changed}
                BEGIN
                    UPDATE device_link SET omitted=omitted+1 WHERE id=1 AND
                        (SELECT count(*) FROM sync_events)>=queue_limit;
                    INSERT INTO sync_events SELECT lower(hex(randomblob(16))), NEW.status, unixepoch()
                        WHERE (SELECT count(*) FROM sync_events)<(SELECT queue_limit FROM device_link WHERE id=1);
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
        "paired": valid_pair_token(link["token"]),
        "matches": link["origin"] == endpoint(),
        **{
            k: link[k]
            for k in ("name", "mode", "synced", "problem", "pending", "queue_limit", "omitted")
        },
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
            if link["problem"] in {"revoked", "invalid_pairing"}:
                raise HTTPException(409, "Disconnect before pairing again.")
            if link["token"] and link["origin"] != url:
                raise HTTPException(409, "Disconnect the previous workspace first.")
            if not link["token"]:
                if not body.code or not body.name.strip():
                    raise HTTPException(422, "Enter a device name and pairing code.")
                try:
                    result = await exchange("pair", {"code": body.code, "name": body.name.strip()})
                    token = result["token"]
                    # Both supported servers return a URL-safe bearer string. Never mark
                    # malformed, missing, or empty acknowledgements as a successful pair.
                    if not valid_pair_token(token):
                        raise ValueError("Invalid pairing acknowledgement")
                except (httpx.HTTPError, KeyError, ValueError, TypeError):
                    raise HTTPException(
                        409, "Pairing failed. Check the service and request a fresh code."
                    ) from None
                with database(path) as db:
                    db.execute(
                        "UPDATE device_link SET origin=?,token=?,name=?,mode='hybrid',problem=NULL",
                        (url, token, body.name.strip()),
                    )
        with database(path) as db:
            if body.mode == "forget":
                db.execute("DELETE FROM sync_events")
                db.execute("DELETE FROM device_link")
                db.execute("INSERT INTO device_link(id) VALUES(1)")
            else:
                db.execute(
                    "UPDATE device_link SET mode=?, problem=CASE WHEN problem IN ('revoked','invalid_pairing') THEN problem END",
                    (body.mode,),
                )
    return {"mode": "local" if body.mode == "forget" else body.mode}


async def sync_once(path):
    async with lock:
        link = state(path)
        if (
            link["mode"] != "hybrid"
            or not valid_pair_token(link["token"])
            or link["origin"] != endpoint()
        ):
            return
        with database(path) as db:
            events = [
                dict(row)
                for row in db.execute("SELECT * FROM sync_events ORDER BY rowid LIMIT 100")
            ]
        try:
            result = await exchange("sync", {"events": events}, link["token"])
            if (
                not isinstance(result, dict)
                or type(result.get("accepted")) is not int
                or result != {"accepted": len(events)}
            ):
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
