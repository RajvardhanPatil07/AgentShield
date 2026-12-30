"""One protected delivery queue per trusted host configuration."""

import base64
import hashlib
import hmac
import json
import os
import re
import sqlite3
import stat
import time
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Query, Request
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


def read_storage_key(path, *, service_owned=False):
    """Return private key bytes or None for a missing/oversized key, never create it."""
    path = Path(path)

    def validate(info):
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or (os.name == "posix" and info.st_mode & 0o077)
            or (service_owned and os.name == "posix" and info.st_uid != os.geteuid())
        ):
            raise ValueError("Expected a private storage key file, not a link")

    try:
        original = path.lstat()
    except FileNotFoundError:
        return None
    validate(original)
    try:
        fd = os.open(
            path,
            os.O_RDONLY
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_BINARY", 0)
            | getattr(os, "O_NONBLOCK", 0),
        )
    except FileNotFoundError:
        return None
    except OSError:
        raise ValueError("Cannot securely open storage key") from None
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(stream.fileno())
        validate(opened)
        if (original.st_dev, original.st_ino) != (opened.st_dev, opened.st_ino):
            raise ValueError("Storage key changed during access")
        # A Fernet key is 44 bytes. Bound reads of malformed files rather than
        # loading arbitrary amounts of data or accepting a truncated key.
        data = stream.read(1025)
        return data.strip() if len(data) <= 1024 else None


class Outbox:
    def __init__(self, folder, config, key, *, external_identity=False, engine=None):
        self._engine = PythonEngine() if engine is None else engine
        self.folder = Path(folder)
        # Keep metadata and operator controls available when the configured key is
        # missing or unusable. Never regenerate or silently replace an existing storage key.
        try:
            self.cipher = Fernet(key)
            self._key_fingerprint = hashlib.sha256(base64.urlsafe_b64decode(key)).hexdigest()
        except (ValueError, TypeError):
            self.cipher = None
            self._key_fingerprint = None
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
            db.execute("CREATE INDEX IF NOT EXISTS by_state ON deliveries(status)")
            db.execute("CREATE INDEX IF NOT EXISTS by_creation ON deliveries(created)")
            db.execute("""CREATE TABLE IF NOT EXISTS journal(
            seq INTEGER PRIMARY KEY,at INTEGER,id TEXT,actor TEXT,state TEXT)""")
            db.execute("CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY,value TEXT)")
            db.execute("INSERT OR IGNORE INTO settings VALUES('paused','0')")
            db.execute("INSERT OR REPLACE INTO settings VALUES('revision',?)", (self.revision,))
            self.maintain(db)

    @staticmethod
    def audit(db, ident, actor, state):
        return db.execute(
            "INSERT INTO journal(at,id,actor,state) VALUES(?,?,?,?)",
            (int(time.time()), ident, actor, state),
        ).lastrowid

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
        usable = self.storage_available(db)
        for r in db.execute(
            "SELECT id FROM deliveries WHERE status IN ('pending','unreadable') AND (created<=? OR revision<>?)",
            (now - TTL, self.revision),
        ).fetchall():
            self.change(db, r["id"], "system", "expired")
        # One unreadable message must not take down the entire queue. Retain only
        # its ciphertext in quarantine for explicit operator recovery/revocation.
        for row in db.execute("SELECT * FROM deliveries WHERE status='pending'").fetchall():
            if not usable or not self.recoverable(row):
                db.execute("UPDATE deliveries SET status='unreadable' WHERE id=?", (row["id"],))
                self.audit(db, row["id"], "system", "unreadable")
        return settings["paused"] == "1"

    def storage_available(self, db):
        if self._key_fingerprint is None:
            return False
        stored = db.execute(
            "SELECT value FROM settings WHERE name='storage_fingerprint'"
        ).fetchone()
        if stored is not None:
            return (
                isinstance(stored[0], str)
                and bool(re.fullmatch(r"[0-9a-f]{64}", stored[0]))
                and hmac.compare_digest(stored[0], self._key_fingerprint)
            )
        # Upgrade a legacy ledger only after validating an existing encrypted request,
        # or when it has no encrypted data. Do not pin a wrong key on unreadable data.
        rows = db.execute(
            "SELECT * FROM deliveries WHERE payload IS NOT NULL AND status IN ('pending','unreadable')"
        ).fetchall()
        if rows and not any(self._can_decode(row) for row in rows):
            return False
        db.execute("INSERT INTO settings VALUES('storage_fingerprint',?)", (self._key_fingerprint,))
        return True

    def change(self, db, ident, actor, state):
        db.execute("UPDATE deliveries SET status=?,payload=NULL WHERE id=?", (state, ident))
        return self.audit(db, ident, actor, state)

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
            if not self.storage_available(db):
                raise HTTPException(503, "Storage key unavailable. Restore the original key.")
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

    def _decode(self, row):
        try:
            if self.cipher is None:
                raise InvalidToken
            decoded = json.loads(self.cipher.decrypt(row["payload"]))
            if not isinstance(decoded, list) or len(decoded) != 4:
                raise InvalidToken
            ident, actor, rev, text = decoded
            if [ident, actor, rev] != [row["id"], row["agent"], row["revision"]] or not isinstance(
                text, str
            ):
                raise InvalidToken
            return text
        except (InvalidToken, TypeError, ValueError, UnicodeError, RecursionError):
            raise HTTPException(
                409, "Stored request unreadable. Restore the original key or revoke the request."
            ) from None

    def _can_decode(self, row):
        try:
            self._decode(row)
        except HTTPException:
            return False
        return True

    def recoverable(self, row):
        return row["revision"] == self.revision and self._can_decode(row)

    def message(self, row):
        if row["revision"] != self.revision:
            raise HTTPException(
                409, "Stored request no longer matches the active host configuration"
            )
        return self._decode(row)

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
            # Persist maintenance/quarantine even when the requested decision is refused.
            with self.transaction() as db:
                self.maintain(db)
            return self._decide(operator, ident, action)

    def _prepare_dispatch(self, ident, sequence):
        """No provider access here; false guarantees a pre-dispatch hold."""
        return True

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
            if row["status"] == "unreadable":
                if action == "deny":
                    self.change(db, ident, operator, "denied")
                    return {"status": "denied"}
                if (
                    action == "recover"
                    and not paused
                    and self.storage_available(db)
                    and self.recoverable(row)
                ):
                    db.execute("UPDATE deliveries SET status='pending' WHERE id=?", (ident,))
                    self.audit(db, ident, operator, "recovered")
                    return {"id": ident, "status": "pending"}
                raise HTTPException(
                    409, "Request unreadable. Restore the original storage key or deny it."
                )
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
            sequence = self.change(db, ident, operator, "sending")
        # An audit hold is a distinct pre-dispatch branch. No provider code has been
        # reached, so release the reservation atomically with its final held status.
        # If the process dies before that transaction, recovery remains conservative:
        # sending is unknown, its reservation survives, and approval cannot replay.
        try:
            ready = self._prepare_dispatch(ident, sequence) is True
        except Exception:
            ready = False
        if not ready:
            with self.transaction() as db:
                if (
                    db.execute(
                        "UPDATE deliveries SET reserved=NULL WHERE id=? AND status='sending'",
                        (ident,),
                    ).rowcount
                    != 1
                ):
                    raise HTTPException(409, "Delivery state changed. Review the current request.")
                self.change(db, ident, operator, "audit_held")
            return {"id": ident, "status": "audit_held"}
        try:
            status = self._deliver(ident, text)
        except Exception:
            status = "unknown"
        if not isinstance(status, str) or status not in {"accepted", "rejected"}:
            status = "unknown"
        with self.transaction() as db:
            self.change(db, ident, operator, status)
        return {"id": ident, "status": status}

    def _recover_dispatch(self):
        try:
            with self.dispatch_lock():
                pass
        except HTTPException as exc:
            if exc.status_code != 409:
                raise

    def _queue_item(self, row):
        item = {k: row[k] for k in ("id", "agent", "status", "rule", "created", "reserved")}
        if row["status"] == "pending":
            try:
                item["message"] = self.message(row)
                item["expires"] = row["created"] + TTL
            except HTTPException:
                # maintain() quarantines unreadable rows; never show a payload
                # or approval control if validation unexpectedly fails again.
                item.update(status="unreadable", recoverable=False)
        if row["status"] == "unreadable":
            item["recoverable"] = self.recoverable(row)
            item["expires"] = row["created"] + TTL
        if row["status"] == "unknown" and row["reserved"] is not None:
            item["reconcile_after"] = row["reserved"] + 60
        return item

    def _queue_metadata(self, db, paused):
        counts = dict(db.execute("SELECT status,count(*) FROM deliveries GROUP BY status"))
        return dict(
            tenant=self.tenant,
            kind=self.destination["kind"],
            target=self.target,
            paused=paused,
            used=self.used(db),
            limit=self.limit,
            status_counts=counts,
            total=sum(counts.values()),
            server_time=int(time.time()),
            storage_available=self.storage_available(db),
        )

    def overview(self):
        """Legacy bounded response; advertise truncation without changing request ordering."""
        self._recover_dispatch()
        with self.transaction() as db:
            paused = self.maintain(db)
            rows = [
                self._queue_item(row)
                for row in db.execute(
                    "SELECT * FROM deliveries ORDER BY (status='pending') DESC, (status='unknown') DESC,rowid DESC LIMIT 500"
                )
            ]
            metadata = self._queue_metadata(db, paused)
            return {**metadata, "requests": rows, "truncated": len(rows) < metadata["total"]}

    def inbox_page(self, *, limit=25, status="attention", q="", cursor=None):
        """Cursor traversal anchored to the newest visible insertion, not mutable status.

        Older pages exclude new insertions until Latest is selected; all status
        counts and eligibility use current database state.
        """
        statuses = {
            "all",
            "attention",
            "pending",
            "unknown",
            "sending",
            "accepted",
            "rejected",
            "audit_held",
            "confirmed",
            "not_delivered",
            "denied",
            "blocked",
            "expired",
            "revoked",
            "unreadable",
        }
        if (
            type(limit) is not int
            or not 1 <= limit <= 100
            or status not in statuses
            or not re.fullmatch(r"[0-9a-fA-F-]{0,36}", q)
        ):
            raise HTTPException(422, "Invalid delivery queue filter")
        self._recover_dispatch()
        clauses, args = [], []
        if status == "attention":
            clauses.append("status IN ('pending','unknown','sending','unreadable','audit_held')")
        elif status != "all":
            clauses.append("status=?")
            args.append(status)
        if q:
            clauses.append("instr(lower(id),?)>0")
            args.append(q.lower())
        fingerprint = digest(json.dumps([status, q.lower(), limit]))[:12]

        def where(extra):
            return " WHERE " + " AND ".join([*clauses, extra])

        with self.transaction() as db:
            paused = self.maintain(db)
            newest = db.execute("SELECT coalesce(max(rowid),0) FROM deliveries").fetchone()[0]
            anchor, direction, boundary = newest, "at", newest
            if cursor is not None:
                try:
                    version, raw_anchor, direction, raw_boundary, signature = cursor.split(".")
                    anchor, boundary = int(raw_anchor), int(raw_boundary)
                    if (
                        version != "1"
                        or signature != fingerprint
                        or direction not in {"at", "older", "newer"}
                        or not 0 <= boundary <= anchor <= newest
                    ):
                        raise ValueError
                except (ValueError, OverflowError):
                    raise HTTPException(
                        422, "Invalid delivery cursor. Return to latest requests."
                    ) from None

            def token(kind, rowid):
                return f"1.{anchor}.{kind}.{rowid}.{fingerprint}"

            pinned = where("rowid<=?")
            pinned_args = (*args, anchor)
            total = db.execute("SELECT count(*) FROM deliveries" + pinned, pinned_args).fetchone()[
                0
            ]
            new_count = db.execute(
                "SELECT count(*) FROM deliveries" + where("rowid>?"), (*args, anchor)
            ).fetchone()[0]
            comparison = {"at": "<=", "older": "<", "newer": ">"}[direction]
            ascending = direction == "newer"

            def fetch(extra, values, asc=False):
                result = list(
                    db.execute(
                        "SELECT deliveries.*,rowid AS queue_rowid FROM deliveries"
                        + pinned
                        + extra
                        + " ORDER BY rowid "
                        + ("ASC" if asc else "DESC")
                        + " LIMIT ?",
                        (*pinned_args, *values, limit),
                    )
                )
                return list(reversed(result)) if asc else result

            rows = fetch(f" AND rowid{comparison}?", (boundary,), ascending)
            if not rows and total:
                rows = fetch("", (), asc=not ascending)
            if rows:
                first, last = rows[0]["queue_rowid"], rows[-1]["queue_rowid"]
                offset = db.execute(
                    "SELECT count(*) FROM deliveries" + pinned + " AND rowid>?",
                    (*pinned_args, first),
                ).fetchone()[0]
                previous = token("newer", first) if offset else None
                following = token("older", last) if offset + len(rows) < total else None
            else:
                first, offset, previous, following = anchor, 0, None, None
            return {
                **self._queue_metadata(db, paused),
                "filtered_total": total,
                "requests": [self._queue_item(row) for row in rows],
                "offset": offset,
                "limit_per_page": limit,
                "cursor": token("at", first),
                "previous_cursor": previous,
                "next_cursor": following,
                "new_count": new_count,
            }

    def receipt(self, agent, ident):
        """Read only the submitting agent's own status, never stored payload or other actors."""
        self._recover_dispatch()
        with self.transaction() as db:
            self.maintain(db)
            row = db.execute(
                "SELECT id,status FROM deliveries WHERE id=? AND agent=?", (ident, agent)
            ).fetchone()
            if row is None:
                raise HTTPException(404, "Unknown request")
            return dict(row)


def configured():
    root = os.environ.get("AGENTSHIELD_OUTBOX")
    if not root:
        return None
    root = Path(root)
    config = root / "config.json"
    if os.name == "posix" and any(p.stat().st_mode & 0o077 for p in (root, config)):
        raise RuntimeError("Delivery directory and files must be private")
    return Outbox(root, json.loads(config.read_text()), read_storage_key(root / "storage.key"))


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


@router.get("/requests/page")
def inbox_page(
    limit: int = Query(default=25, ge=1, le=100),
    status: str = Query(default="attention", max_length=24),
    q: str = Query(default="", max_length=36),
    cursor: str | None = Query(default=None, max_length=100),
    user=Depends(operator),
):
    service, name = user
    return {**service.inbox_page(limit=limit, status=status, q=q, cursor=cursor), "operator": name}


@router.get("/requests/{ident}/receipt")
def agent_receipt(ident: UUID, user=Depends(principal)):
    service, name, role = user
    if role != "agent":
        raise HTTPException(403, "Agent required")
    return service.receipt(name, str(ident))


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
        if mode == "resume" and not service.storage_available(db):
            raise HTTPException(409, "Restore the original storage key before resuming")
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
            for row in db.execute(
                "SELECT id FROM deliveries WHERE status IN ('pending','unreadable')"
            ).fetchall():
                service.change(db, row["id"], name, "revoked")
        service.audit(db, None, name, mode)
    return {"paused": mode == "pause"}


@router.get("/audit")
def export(user=Depends(operator)):
    service, name = user
    # Preserve the existing response fields and cap, but never present a partial
    # retained journal as a complete export. Use the anchor and cursor to page.
    return audit_page(service, limit=10_000)


def audit_page(service, *, limit, anchor=None, before=None):
    """Export metadata only, pinned to a retained-journal high-water sequence.

    A cursor is an exclusive sequence boundary, not an offset. Concurrent
    events cannot duplicate or shift records on already-started export pages.
    Retention may still remove older records, so report current retained bounds
    rather than asserting that all historical records are present.
    """
    maximum = 2**63 - 1
    if (
        type(limit) is not int
        or not 1 <= limit <= 10_000
        or (anchor is not None and (type(anchor) is not int or not 0 <= anchor <= maximum))
        or (before is not None and (type(before) is not int or not 1 <= before <= maximum))
        or (before is not None and (anchor is None or before > anchor))
    ):
        raise HTTPException(422, "Invalid audit export cursor")
    with service.transaction() as db:
        service.maintain(db)
        retained = db.execute("SELECT count(*),min(seq),max(seq) FROM journal").fetchone()
        retained_total, oldest, latest = retained
        latest = latest or 0
        if anchor is None:
            anchor = latest
        elif anchor > latest:
            raise HTTPException(
                422, "Audit export anchor is no longer available; start a new export"
            )
        snapshot_total = db.execute(
            "SELECT count(*) FROM journal WHERE seq<=?", (anchor,)
        ).fetchone()[0]
        conditions = "seq<=?"
        params = [anchor]
        if before is not None:
            conditions += " AND seq<?"
            params.append(before)
        rows = list(
            db.execute(
                "SELECT * FROM journal WHERE " + conditions + " ORDER BY seq DESC LIMIT ?",
                (*params, limit + 1),
            )
        )
        more = len(rows) > limit
        events = [dict(row) for row in rows[:limit]]
        return {
            "tenant": service.tenant,
            "scope": "retained_journal",
            "events": events,
            "retained_total": retained_total,
            "snapshot_total": snapshot_total,
            "returned": len(events),
            "truncated": more,
            "anchor": anchor,
            "next_before": events[-1]["seq"] if more else None,
            "oldest_retained_sequence": oldest,
            "latest_sequence": latest or None,
            "page_sha256": digest(json.dumps(events, separators=(",", ":"), sort_keys=True)),
        }


@router.get("/audit/page")
def export_page(
    request: Request,
    limit: int = 1000,
    anchor: int | None = None,
    before: int | None = None,
    user=Depends(operator),
):
    service, _ = user
    keys = [key for key, _ in request.query_params.multi_items()]
    if (
        set(keys) - {"limit", "anchor", "before"}
        or len(keys) != len(set(keys))
        or not 1 <= limit <= 1000
    ):
        raise HTTPException(422, "Invalid audit export query")
    return audit_page(service, limit=limit, anchor=anchor, before=before)
