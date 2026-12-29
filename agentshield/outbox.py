"""One protected delivery queue per trusted host configuration."""

import hashlib
import hmac
import json
import os
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import UUID

from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from . import delivery
from .core import Call, Intent, Runtime, Tool
from .engines.reference import PythonEngine
from .privacy import POLICY_VERSION

router = APIRouter(prefix="/outbox")
NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}")
TTL = 600


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class Outbox:
    def __init__(self, folder, config, key, *, external_identity=False, engine=None):
        self._engine = PythonEngine() if engine is None else engine
        self.folder = Path(folder)
        self.cipher = Fernet(key)
        self.tenant = config["tenant"]
        self.accounts = config["accounts"]
        self.external_identity = external_identity
        self.destination = config["destination"]
        self.limit = config["daily_limit"]
        delivery.validate(self.destination)
        if (
            not NAME.fullmatch(self.tenant)
            or type(self.limit) is not int
            or not 1 <= self.limit <= 10000
        ):
            raise ValueError("Invalid tenant or daily limit")
        if (
            "system" in self.accounts
            or bool(self.accounts) == external_identity
            or not all(
                NAME.fullmatch(k)
                and v["role"] in {"agent", "operator"}
                and re.fullmatch("[0-9a-f]{64}", v["digest"])
                for k, v in self.accounts.items()
            )
        ):
            raise ValueError("Invalid identity registry")
        if len({v["digest"] for v in self.accounts.values()}) != len(self.accounts):
            raise ValueError("Duplicate credentials")
        self.target = (
            self.destination.get("recipient")
            if self.destination["kind"] == "email"
            else self.destination["url"]
        )
        if len(self.target) > 512 or not self.evaluate("Public update")[0]:
            raise ValueError("Destination is outside outbound policy")
        self.revision = digest(json.dumps([config, POLICY_VERSION], sort_keys=True))
        self.db_path = self.folder / (self.tenant + ".sqlite3")
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not self.db_path.exists():
            self.db_path.touch(mode=0o600, exist_ok=True)
        with self.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS deliveries(
            id TEXT PRIMARY KEY, agent TEXT NOT NULL, payload BLOB, revision TEXT,
            created INTEGER, status TEXT, reserved INTEGER, rule TEXT)""")
            db.execute("CREATE INDEX IF NOT EXISTS by_time ON deliveries(reserved)")
            db.execute("""CREATE TABLE IF NOT EXISTS journal(
            seq INTEGER PRIMARY KEY,at INTEGER,id TEXT,actor TEXT,state TEXT)""")
            db.execute("CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY,value TEXT)")
            db.execute("INSERT OR IGNORE INTO settings VALUES('paused','0')")
            db.execute("INSERT OR REPLACE INTO settings VALUES('revision',?)", (self.revision,))

    @staticmethod
    def audit(db, ident, actor, state):
        db.execute(
            "INSERT INTO journal(at,id,actor,state) VALUES(?,?,?,?)",
            (int(time.time()), ident, actor, state),
        )

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.db_path, timeout=5)) as db, db:
            db.execute("PRAGMA secure_delete=ON")
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            yield db

    def maintain(self, db):
        now = int(time.time())
        settings = dict(db.execute("SELECT name,value FROM settings"))
        if settings["revision"] != self.revision:
            raise HTTPException(409, "Host configuration changed. Restart the service.")
        for r in db.execute(
            "SELECT id FROM deliveries WHERE status='pending' AND (created<=? OR revision<>?)",
            (now - TTL, self.revision),
        ).fetchall():
            self.change(db, r["id"], "system", "expired")
        return settings["paused"] == "1"

    def change(self, db, ident, actor, state):
        db.execute("UPDATE deliveries SET status=?,payload=NULL WHERE id=?", (state, ident))
        self.audit(db, ident, actor, state)

    def evaluate(self, message):
        email = self.destination["kind"] == "email"
        intent = Intent(recipients={self.target}) if email else Intent(webhooks={self.target})
        event = Runtime({}, intent, engine=self._engine).preview_write(
            Call(Tool.SEND_EMAIL if email else Tool.POST_WEBHOOK, self.target, message)
        )
        return event.verdict == "ALLOW", event.rule

    def submit(self, actor, ident, message):
        if (
            not message.strip()
            or len(message) > 4000
            or any(ord(c) < 32 and c not in "\n\t" for c in message)
        ):
            raise HTTPException(422, "Invalid message")
        try:
            allowed, rule = self.evaluate(message)
        except (ValueError, UnicodeError):
            raise HTTPException(422, "Invalid message or destination") from None
        with self.transaction() as db:
            if self.maintain(db):
                raise HTTPException(409, "Delivery is paused")
            if (
                db.execute(
                    "SELECT count(*) FROM deliveries WHERE created>?", (time.time() - 3600,)
                ).fetchone()[0]
                >= 500
            ):
                raise HTTPException(429, "Hourly submission limit reached")
            status = "pending" if allowed else "blocked"
            blob = (
                self.cipher.encrypt(json.dumps([ident, actor, self.revision, message]).encode())
                if allowed
                else None
            )
            try:
                db.execute(
                    "INSERT INTO deliveries VALUES(?,?,?,?,?,?,NULL,?)",
                    (ident, actor, blob, self.revision, int(time.time()), status, rule),
                )
            except sqlite3.IntegrityError:
                raise HTTPException(409, "Request identifier already used") from None
            self.audit(db, ident, actor, status)
        return {"id": ident, "status": status, "rule": rule}

    def message(self, row):
        ident, actor, rev, text = json.loads(self.cipher.decrypt(row["payload"]))
        if [ident, actor, rev] != [row["id"], row["agent"], self.revision]:
            raise HTTPException(409, "Invalid stored request")
        return text

    def used(self, db):
        return db.execute(
            "SELECT count(*) FROM deliveries WHERE reserved>=?",
            (int(time.time()) // 86400 * 86400,),
        ).fetchone()[0]

    @contextmanager
    def dispatch_lock(self):
        """A separate SQLite lock spans network I/O, leaving the queue readable.
        The OS releases it on process death. Only its holder can recover a send.
        """
        with closing(
            sqlite3.connect(self.db_path.with_suffix(".dispatch.sqlite3"), timeout=0)
        ) as lock:
            try:
                lock.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError:
                raise HTTPException(409, "Delivery in progress. Refresh the queue.") from None
            with self.transaction() as db:
                for row in db.execute(
                    "SELECT id FROM deliveries WHERE status='sending'"
                ).fetchall():
                    self.change(db, row["id"], "system", "unknown")
            yield

    def decide(self, operator, ident, action):
        with self.dispatch_lock():
            return self._decide(operator, ident, action)

    def _deliver(self, ident, text):
        return delivery.send(self.destination, ident, text)

    def _decide(self, operator, ident, action):
        with self.transaction() as db:
            paused = self.maintain(db)
            row = db.execute("SELECT * FROM deliveries WHERE id=?", (ident,)).fetchone()
            if not row:
                raise HTTPException(404, "Unknown request")
            if row["agent"] == operator:
                raise HTTPException(403, "Independent reviewer required")
            if action in ("confirmed", "not_delivered"):
                if (
                    row["status"] != "unknown"
                    or not row["reserved"]
                    or time.time() - row["reserved"] < 60
                ):
                    raise HTTPException(409, "Check the provider after 60 seconds")
                self.change(db, ident, operator, action)
                return {"status": action}
            if row["status"] != "pending" or paused:
                raise HTTPException(409, "No active proposal")
            if action == "deny":
                self.change(db, ident, operator, "denied")
                return {"status": "denied"}
            if action != "approve" or self.used(db) >= self.limit:
                raise HTTPException(409, "Invalid action or daily send limit reached")
            text = self.message(row)
            if not self.evaluate(text)[0]:
                raise HTTPException(409, "Policy refused delivery")
            # Commit before I/O. A crash can never make this approval replayable.
            db.execute("UPDATE deliveries SET reserved=? WHERE id=?", (int(time.time()), ident))
            self.audit(db, ident, operator, "approved")
            self.change(db, ident, operator, "sending")
        try:
            status = self._deliver(ident, text)
        except Exception:
            status = "unknown"
        if status not in {"accepted", "rejected", "audit_held"}:
            status = "unknown"
        with self.transaction() as db:
            self.change(db, ident, operator, status)
        return {"id": ident, "status": status}

    def overview(self):
        try:
            with self.dispatch_lock():
                pass
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
        with self.transaction() as db:
            paused = self.maintain(db)
            rows = []
            for row in db.execute(
                "SELECT * FROM deliveries ORDER BY (status='pending') DESC, (status='unknown') DESC,rowid DESC LIMIT 500"
            ):
                item = {k: row[k] for k in ("id", "agent", "status", "rule", "created", "reserved")}
                if row["status"] == "pending":
                    item["message"] = self.message(row)
                    item["expires"] = row["created"] + TTL
                rows.append(item)
            return dict(
                tenant=self.tenant,
                kind=self.destination["kind"],
                target=self.target,
                paused=paused,
                used=self.used(db),
                limit=self.limit,
                requests=rows,
            )


def configured():
    root = os.environ.get("AGENTSHIELD_OUTBOX")
    if not root:
        return None
    root = Path(root)
    files = [root / "config.json", root / "storage.key"]
    if os.name == "posix" and any(p.stat().st_mode & 0o077 for p in [root, *files]):
        raise RuntimeError("Delivery directory and files must be private")
    return Outbox(root, json.loads(files[0].read_text()), files[1].read_bytes().strip())


def principal(request: Request):
    service = request.app.state.outbox
    if not service:
        raise HTTPException(503, "Delivery disabled")
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer ") and 39 <= len(auth) <= 200:
        hashed = digest(auth[7:])
        for name, account in service.accounts.items():
            if hmac.compare_digest(account["digest"], hashed):
                return service, name, account["role"]
    raise HTTPException(401, "Delivery key required")


def operator(user=Depends(principal)):
    service, name, role = user
    if role != "operator":
        raise HTTPException(403, "Operator required")
    return service, name


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    message: str = Field(min_length=1, max_length=4000)


@router.get("/enabled")
def enabled(request: Request):
    return {"enabled": request.app.state.outbox is not None}


@router.post("/requests", status_code=201)
def submit(body: Proposal, user=Depends(principal)):
    service, name, role = user
    if role != "agent":
        raise HTTPException(403, "Agent required")
    return service.submit(name, str(body.id), body.message)


@router.get("/requests")
def inbox(user=Depends(operator)):
    service, name = user
    return {**service.overview(), "operator": name}


@router.post("/requests/{ident}/{action}")
def decide(ident: UUID, action: str, user=Depends(operator)):
    service, name = user
    return service.decide(name, str(ident), action)


@router.post("/control/{mode}")
def control(mode: str, user=Depends(operator)):
    service, name = user
    if mode not in {"pause", "resume"}:
        raise HTTPException(422, "Unknown control")
    with service.transaction() as db:
        service.maintain(db)
        if (
            mode == "resume"
            and service.external_identity
            and db.execute(
                "SELECT 1 FROM deliveries WHERE status IN ('unknown','sending') LIMIT 1"
            ).fetchone()
        ):
            raise HTTPException(409, "Reconcile unresolved deliveries before resuming")
        db.execute(
            "UPDATE settings SET value=? WHERE name='paused'", ("1" if mode == "pause" else "0",)
        )
        if mode == "pause":
            for row in db.execute("SELECT id FROM deliveries WHERE status='pending'").fetchall():
                service.change(db, row["id"], name, "revoked")
        service.audit(db, None, name, mode)
    return {"paused": mode == "pause"}


@router.get("/audit")
def export(user=Depends(operator)):
    service, name = user
    with service.transaction() as db:
        service.maintain(db)
        return {
            "tenant": service.tenant,
            "events": [
                dict(row)
                for row in db.execute("SELECT * FROM journal ORDER BY seq DESC LIMIT 10000")
            ],
        }
