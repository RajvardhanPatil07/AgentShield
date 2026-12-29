"""Redacted activity, deterministic review priority and subordinate permissions."""

import hashlib
import secrets
from uuid import uuid4

from .core import Tool


def risk(event, *, pending=True):
    factors = []
    if event["rule"].startswith("restricted_"):
        factors.append(("Restricted content", 70))
    elif event["verdict"] == "BLOCK":
        factors.append(("Policy violation", 45))
    if event["target_origin"] == "untrusted_source_match":
        factors.append(("Destination from untrusted content", 30))
    if event["taint"]:
        factors.append(("Confidential context", 25))
    if event["tool"] == Tool.POST_WEBHOOK:
        factors.append(("Webhook delivery", 15))
    if pending and event["verdict"] == "PENDING":
        factors.append(("Human decision required", 10))
    return {"score": min(100, sum(points for _, points in factors)), "factors": factors}


def activity(row):
    final = row["events"][-1]
    return dict(
        id=row["id"],
        agent=row["agent"],
        actor=row.get("delegate") or row["agent"],
        at=row["decision_time"] or row["created"],
        status=row["status"],
        tool=final["tool"],
        rule=final["rule"],
        receipt=row["receipt"],
        **risk(final, pending=row["status"] == "pending"),
    )


def digest(key):
    return hashlib.sha256(key.encode()).hexdigest()


def issue(db, agent, revision, label, expires, limit):
    key = secrets.token_urlsafe(32)
    ident = uuid4().hex
    db.execute(
        "INSERT INTO delegates VALUES(?,?,?,?,?,?,?,0,0)",
        (ident, digest(key), agent, revision, label, expires, limit),
    )
    return {"id": ident, "key": key, "expires": expires}


def verify_delegate(db, agent, revision, now, *, key=None, ident=None):
    if key is not None:
        row = db.execute("SELECT * FROM delegates WHERE digest=?", (digest(key),)).fetchone()
    else:
        row = db.execute("SELECT * FROM delegates WHERE id=?", (ident,)).fetchone()
    if (
        not row
        or row["agent"] != agent
        or row["revision"] != revision
        or row["revoked"]
        or row["expires"] <= now
        or row["used"] >= row["budget"]
    ):
        raise PermissionError("Delegation inactive or outside parent authority")
    return row


def revoke_child(db, ident, now):
    db.execute("UPDATE delegates SET revoked=1 WHERE id=?", (ident,))
    db.execute(
        """UPDATE requests SET status='revoked',decision_time=? WHERE status='pending'
        AND json_extract(snapshot,'$.delegate_id')=?""",
        (now, ident),
    )


def consume_child(db, ident, now):
    db.execute("UPDATE delegates SET used=used+1 WHERE id=?", (ident,))
    if db.execute("SELECT used>=budget FROM delegates WHERE id=?", (ident,)).fetchone()[0]:
        revoke_child(db, ident, now)
