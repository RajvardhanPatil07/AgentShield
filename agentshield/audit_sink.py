"""Forward the local outbox journal to one configured HTTPS collector."""

import hashlib
import json
import sqlite3
import time
from contextlib import closing
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx

BATCH_SIZE = 100
_STATES = {
    "started",
    "heartbeat",
    "audit_held",
    "pending",
    "blocked",
    "expired",
    "denied",
    "approved",
    "sending",
    "accepted",
    "rejected",
    "unknown",
    "confirmed",
    "not_delivered",
    "revoked",
    "unreadable",
    "recovered",
    "pause",
    "resume",
}


class AuditSinkError(RuntimeError):
    """A safe error indicating that audit delivery could not be confirmed."""


class AuditSink:
    def __init__(self, service, url: str, token: str):
        try:
            parsed = urlsplit(url)
            valid = (
                parsed.scheme == "https"
                and parsed.hostname
                and parsed.port != 0
                and parsed.username is None
                and not parsed.query
                and not parsed.fragment
                and not any(c.isspace() or c == "\\" for c in url)
            )
        except ValueError:
            valid = False
        if (
            not valid
            or not isinstance(token, str)
            or not token
            or any(ord(c) < 33 or ord(c) > 126 for c in token)
        ):
            raise AuditSinkError("Invalid audit collector configuration")
        self.service = service
        self.url = url
        self.token = token
        self.collector = hashlib.sha256(url.encode()).hexdigest()
        try:
            with service.transaction() as db:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS audit_sink (singleton INTEGER PRIMARY KEY CHECK(singleton=1), collector TEXT NOT NULL, source TEXT NOT NULL, cursor INTEGER NOT NULL)"
                )
                row = db.execute("SELECT collector FROM audit_sink WHERE singleton=1").fetchone()
                if row is None:
                    db.execute(
                        "INSERT INTO audit_sink VALUES (1, ?, ?, 0)", (self.collector, uuid4().hex)
                    )
                elif row[0] != self.collector:
                    raise AuditSinkError("Audit collector differs from the persisted configuration")
        except sqlite3.Error:
            raise AuditSinkError("Audit ledger unavailable") from None

    def pending(self) -> int:
        try:
            with self.service.transaction() as db:
                cursor = db.execute("SELECT cursor FROM audit_sink WHERE singleton=1").fetchone()[0]
                return db.execute(
                    "SELECT count(*) FROM journal WHERE seq > ?", (cursor,)
                ).fetchone()[0]
        except (sqlite3.Error, TypeError):
            raise AuditSinkError("Audit ledger unavailable") from None

    def flush(self, *, deadline=None) -> int:
        # The caller may supply one absolute deadline for a multi-batch drain.
        deadline = (
            min(deadline, time.monotonic() + 15) if deadline is not None else time.monotonic() + 15
        )
        try:
            with closing(
                sqlite3.connect(self.service.db_path.with_suffix(".audit-lock.sqlite3"), timeout=0)
            ) as lock:
                lock.execute("BEGIN IMMEDIATE")
                with self.service.transaction() as db:
                    source, cursor = db.execute(
                        "SELECT source, cursor FROM audit_sink WHERE singleton=1"
                    ).fetchone()
                    rows = db.execute(
                        "SELECT seq, at, state, id, actor FROM journal WHERE seq > ? ORDER BY seq LIMIT ?",
                        (cursor, BATCH_SIZE),
                    ).fetchall()
                if not rows:
                    return 0
                events = []
                for row in rows:
                    seq, at, state, request_id, actor = row
                    if state not in _STATES or type(seq) is not int or type(at) is not int:
                        raise AuditSinkError("Invalid audit event")
                    if not isinstance(actor, str):
                        raise AuditSinkError("Invalid audit event")
                    if request_id is not None:
                        try:
                            request_id = str(UUID(request_id))
                        except (ValueError, TypeError, AttributeError):
                            raise AuditSinkError("Invalid audit event") from None
                    actor_hash = hashlib.sha256((source + ":" + actor).encode()).hexdigest()
                    events.append(
                        {
                            "event_id": f"{source}:{seq}",
                            "sequence": seq,
                            "timestamp": at,
                            "state": state,
                            "request_id": request_id,
                            "actor_hash": actor_hash,
                            "tenant": self.service.tenant,
                        }
                    )
                expected = [event["event_id"] for event in events]
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise AuditSinkError("Audit drain deadline exceeded")
                with httpx.Client(
                    trust_env=False, follow_redirects=False, timeout=min(10, remaining)
                ) as client:
                    with client.stream(
                        "POST",
                        self.url,
                        headers={
                            "Authorization": f"Bearer {self.token}",
                            "Accept-Encoding": "identity",
                        },
                        json={"events": events},
                    ) as response:
                        if (
                            response.status_code != 200
                            or response.headers.get("content-encoding", "identity").lower()
                            != "identity"
                        ):
                            raise AuditSinkError("Audit collector did not confirm the batch")
                        data = b""
                        for chunk in response.iter_bytes():
                            data += chunk
                            if len(data) > 65536 or time.monotonic() > deadline:
                                raise AuditSinkError("Invalid audit collector acknowledgment")
                if time.monotonic() > deadline:
                    raise AuditSinkError("Audit drain deadline exceeded")
                try:
                    ack = json.loads(data)
                except (ValueError, UnicodeError, RecursionError):
                    raise AuditSinkError("Invalid audit collector acknowledgment") from None
                if not isinstance(ack, dict) or ack.get("acknowledged") != expected:
                    raise AuditSinkError("Invalid audit collector acknowledgment")
                with self.service.transaction() as db:
                    updated = db.execute(
                        "UPDATE audit_sink SET cursor=? WHERE singleton=1 AND collector=? AND source=? AND cursor=?",
                        (rows[-1][0], self.collector, source, cursor),
                    )
                    if updated.rowcount != 1:
                        raise AuditSinkError("Audit cursor changed")
                return len(events)
        except (sqlite3.Error, httpx.HTTPError, OSError):
            raise AuditSinkError("Audit forwarding unavailable") from None
