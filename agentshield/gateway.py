"""Trusted, local host API. One request covers a read history and one exact write."""

import json
import sqlite3
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing, contextmanager
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

from . import operations
from .core import READS, WRITES, Call, Intent, Runtime, Source, Tool
from .privacy import POLICY_VERSION, display_text, restricted_kind

FEEDBACK = ("verify_destination", "remove_sensitive_data", "narrow_scope")
POLICIES = ("strict", "review", "read_only")
Handler = Callable[[Call], object]


class Conflict(Exception):
    """Decision was already consumed or is no longer eligible."""


class UnmappedProposal(Conflict):
    """A legacy proposal reservation exists, but no receipt was linked to it."""


def assess(
    sources: Mapping[str, Source],
    intent: Intent,
    calls: Sequence[Call],
    policy: str,
    *,
    engine=None,
) -> list[dict]:
    """Evaluate a fixed proposal sequence without executing a write."""
    if policy not in POLICIES:
        raise ValueError("Unknown policy")
    if not calls or calls[-1].tool not in WRITES or any(c.tool not in READS for c in calls[:-1]):
        raise ValueError("Expected a read history followed by one outbound proposal")
    runtime = Runtime(sources, intent, engine=engine)
    events = []
    for call in calls:
        event = runtime.invoke(call) if call.tool in READS else runtime.preview_write(call)
        events.append({**asdict(event), "payload": display_text(call.payload)})
    last = events[-1]
    if any(row["verdict"] == "BLOCK" for row in events[:-1]):
        last.update(verdict="BLOCK", rule="invalid_history", reason="A preceding read was denied")
    elif last["verdict"] == "ALLOW":
        if policy == "read_only":
            last.update(
                verdict="BLOCK", rule="read_only", reason="Read-only policy forbids outbound calls"
            )
        elif policy == "review":
            last.update(
                verdict="PENDING",
                rule="operator_review",
                reason="An operator must approve this exact action",
            )
    return events


def apply_controls(final: dict, restriction: tuple[str, str] | None, needs_review: bool):
    """Layer host controls onto a preview without weakening a policy refusal."""
    if final["verdict"] == "BLOCK":
        return
    if restriction:
        final.update(verdict="BLOCK", rule=restriction[0], reason=restriction[1])
    elif needs_review:
        final.update(
            verdict="PENDING",
            rule="operator_review",
            reason="The operator requires approval for every send.",
        )


class Gateway:
    """Keep this object and its SQLite file under the control of the trusted host."""

    def __init__(self, path: Path | str, *, clock: Callable[[], float] = time.time, engine=None):
        self._engine = engine
        self.path = Path(path)
        self.clock = clock
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path.touch(mode=0o600, exist_ok=True)
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS requests(
                id TEXT PRIMARY KEY, status TEXT NOT NULL, expires REAL NOT NULL,
                decision_time REAL, receipt TEXT NOT NULL, snapshot TEXT NOT NULL)""")

            db.execute("""CREATE TABLE IF NOT EXISTS proposal_ids(
                agent TEXT NOT NULL, proposal TEXT NOT NULL, PRIMARY KEY(agent,proposal))""")
            # Keep a receipt pointer separate from the legacy uniqueness table. Old
            # databases retain their reservation IDs and can still reject duplicates.
            db.execute("""CREATE TABLE IF NOT EXISTS proposal_receipts(
                agent TEXT NOT NULL, proposal TEXT NOT NULL, request_id TEXT NOT NULL,
                PRIMARY KEY(agent,proposal))""")
            db.execute("""CREATE TABLE IF NOT EXISTS delegates(
                id TEXT PRIMARY KEY,digest TEXT UNIQUE,agent TEXT,revision TEXT,label TEXT,
                expires REAL,budget INTEGER,used INTEGER,revoked INTEGER)""")
            db.execute(
                "CREATE TABLE IF NOT EXISTS reviewed_permits(agent TEXT PRIMARY KEY, revision TEXT)"
            )
            db.execute("""CREATE TABLE IF NOT EXISTS controls(
                agent TEXT PRIMARY KEY, revision TEXT NOT NULL, mode TEXT NOT NULL,
                tool TEXT, target TEXT, expires REAL, budget INTEGER, used INTEGER NOT NULL)""")

    @staticmethod
    def _control(db, agent):
        row = db.execute(
            "SELECT *, EXISTS(SELECT 1 FROM reviewed_permits r WHERE r.agent=controls.agent AND r.revision=controls.revision) AS review_all FROM controls WHERE agent=?",
            (agent,),
        ).fetchone()
        return dict(row) if row else None

    def controls(self, agent):
        with self._db() as db:
            return self._state(db, agent)

    def _state(self, db, agent):
        row = self._control(db, agent)
        if not row:
            return {"agent": agent, "mode": "standard", "revision": None, "state": "standard"}
        row["state"] = row["mode"]
        if row["mode"] == "limited":
            row["remaining"] = row["budget"] - row["used"]
            if row["expires"] <= self.clock():
                row["state"] = "expired"
            elif not row["remaining"]:
                row["state"] = "exhausted"
        return row

    @staticmethod
    def _revoke(db, agent, now):
        return db.execute(
            """UPDATE requests SET status='revoked', decision_time=?
            WHERE status='pending' AND json_extract(snapshot,'$.agent')=?""",
            (now, agent),
        ).rowcount

    def configure(
        self,
        agent: str,
        mode: str,
        *,
        revision: str | None = None,
        tool: Tool | None = None,
        target: str | None = None,
        budget: int | None = None,
        ttl: int | None = None,
        review_all: bool = False,
    ) -> dict:
        """Trusted operator only. Replacing a permit closes all outstanding reviews for this agent."""
        if (
            mode not in {"review", "paused", "limited"}
            or not isinstance(agent, str)
            or not agent.strip()
        ):
            raise ValueError("Invalid operator control")
        if type(review_all) is not bool or (review_all and mode != "limited"):
            raise ValueError("Review option requires a permit")
        if mode == "limited":
            if (
                not isinstance(tool, Tool)
                or tool not in WRITES
                or not isinstance(target, str)
                or not target.strip()
                or "*" in target
                or restricted_kind(target)
            ):
                raise ValueError("One exact outbound scope required")
            Call(tool, target)
            if (
                type(budget) is not int
                or not 1 <= budget <= 100
                or type(ttl) is not int
                or not 1 <= ttl <= 3600
            ):
                raise ValueError("Invalid action limit or duration")
        elif any(x is not None for x in (tool, target, budget, ttl)):
            raise ValueError("Only limited permits take scope and budget")
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            old = self._control(db, agent)
            if mode != "paused" and revision != (old["revision"] if old else None):
                raise Conflict("Controls changed. Refresh before replacing them.")
            now = self.clock()
            self._expire(db, now)
            revoked = self._revoke(db, agent, now)
            if not (mode == "paused" and old and old["mode"] == "paused"):
                db.execute(
                    "INSERT OR REPLACE INTO controls VALUES(?,?,?,?,?,?,?,0)",
                    (agent, uuid4().hex, mode, tool, target, now + ttl if ttl else None, budget),
                )
            if review_all:
                db.execute(
                    "INSERT OR REPLACE INTO reviewed_permits SELECT agent,revision FROM controls WHERE agent=?",
                    (agent,),
                )
            return {**self._state(db, agent), "revoked": revoked}

    @staticmethod
    def _restriction(control, revision, tool, target, now):
        if control and control["mode"] == "paused":
            return "operator_stop", "The operator stopped this agent."
        if revision != (control["revision"] if control else None) and not (
            control and control["mode"] == "review" and revision is None
        ):
            return "permit_changed", "This permission changed. Submit a new request."
        if control and control["mode"] == "limited":
            if now >= control["expires"]:
                return "permit_expired", "The permission expired. Ask for a new permit."
            if control["tool"] != tool or control["target"] != target:
                return "permit_scope", "The tool or destination is outside the active permit."
            if control["used"] >= control["budget"]:
                return "permit_exhausted", "No sends remain on this permit."
        return None

    def _reserve(self, db, control, now):
        if control and control["mode"] == "limited":
            db.execute("UPDATE controls SET used=used+1 WHERE agent=?", (control["agent"],))
            if control["used"] + 1 == control["budget"]:
                self._revoke(db, control["agent"], now)

    @contextmanager
    def _db(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            yield db

    def _expire(self, db, now):
        db.execute(
            "UPDATE requests SET status='expired', decision_time=expires WHERE status='pending' AND expires<=?",
            (now,),
        )

    @staticmethod
    def _record(row):
        values = dict(row)
        record = {**json.loads(values.pop("snapshot")), **values}
        if record.get("policy_version") != POLICY_VERSION:
            for events in [record["events"], *record["alternatives"].values()]:
                for event in events:
                    event["payload"] = display_text(event["payload"])
                    event["target"] = display_text(event["target"])
        return record

    def get(self, request_id: str) -> dict:
        with self._db() as db:
            self._expire(db, self.clock())
            row = db.execute("SELECT * FROM requests WHERE id=?", (request_id,)).fetchone()
            if not row:
                raise KeyError(request_id)
            return self._record(row)

    def recent(self, limit: int = 100) -> list[dict]:
        with self._db() as db:
            self._expire(db, self.clock())
            rows = db.execute(
                """SELECT * FROM requests
                ORDER BY (status='pending') DESC,rowid DESC LIMIT ?""",
                (limit,),
            )
            return [self._record(row) for row in rows]

    def inbox_page(
        self,
        *,
        limit: int = 25,
        offset: int = 0,
        status: str = "all",
        q: str = "",
        pagination: str = "offset",
        cursor: str | None = None,
    ):
        """Return a consistent filtered page and a queue-wide pending count.

        Search only metadata, never message text or raw source content.
        """
        if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or offset < 0:
            raise ValueError("Invalid inbox page")
        if pagination not in {"offset", "cursor"} or (
            cursor is not None and pagination != "cursor"
        ):
            raise ValueError("Invalid pagination mode")
        if pagination == "cursor" and offset:
            raise ValueError("Use the next or previous cursor instead of an offset")
        if status not in {
            "all",
            "pending",
            "approved",
            "denied",
            "blocked",
            "allowed",
            "revision",
            "expired",
            "revoked",
        }:
            raise ValueError("Unknown inbox status")
        clauses = []
        args = []
        if status != "all":
            clauses.append("status=?")
            args.append(status)
        if query := q.strip().lower():
            clauses.append(
                "("
                + " OR ".join(
                    f"instr(lower(coalesce({field},'')),?)>0"
                    for field in (
                        "id",
                        "status",
                        "json_extract(snapshot,'$.agent')",
                        "json_extract(snapshot,'$.delegate')",
                        "json_extract(snapshot,'$.scenario_id')",
                    )
                )
                + ")"
            )
            args.extend([query] * 5)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self._db() as db:
            self._expire(db, self.clock())
            pending = db.execute("SELECT count(*) FROM requests WHERE status='pending'").fetchone()[
                0
            ]
            if pagination == "cursor":
                return self._cursor_page(db, clauses, args, pending, limit, status, q, cursor)
            total = db.execute("SELECT count(*) FROM requests" + where, args).fetchone()[0]
            offset = min(offset, ((total - 1) // limit) * limit) if total else 0
            rows = db.execute(
                "SELECT * FROM requests"
                + where
                + " ORDER BY (status='pending') DESC,rowid DESC LIMIT ? OFFSET ?",
                (*args, limit, offset),
            )
            return {
                "records": [self._record(row) for row in rows],
                "pending_count": pending,
                "total": total,
                "limit": limit,
                "offset": offset,
            }

    def _cursor_page(self, db, clauses, args, pending, limit, status, q, cursor):
        """An anchored, immutable insertion order for safe navigation during arrivals.

        The high-water row ID excludes arrivals from an older page until the
        operator refreshes the latest page. Status filters remain live; they
        can remove a row without moving any other row ahead of the boundary.
        """
        newest = db.execute("SELECT coalesce(max(rowid),0) FROM requests").fetchone()[0]
        anchor = newest
        direction, boundary = "at", newest
        fingerprint = sha256(json.dumps([status, q.strip().lower(), limit]).encode()).hexdigest()[
            :12
        ]
        if cursor is not None:
            try:
                version, raw_anchor, direction, raw_boundary, supplied = cursor.split(".")
                anchor, boundary = int(raw_anchor), int(raw_boundary)
                if (
                    version != "1"
                    or supplied != fingerprint
                    or direction not in ("at", "older", "newer")
                    or not 0 <= boundary <= anchor <= newest
                    or anchor > 2**63 - 1
                ):
                    raise ValueError
            except (ValueError, OverflowError):
                raise ValueError("Invalid inbox cursor. Return to latest requests.") from None

        def token(kind, key):
            return f"1.{anchor}.{kind}.{key}.{fingerprint}"

        def condition(extra):
            return " WHERE " + " AND ".join([*clauses, extra])

        pinned = condition("rowid<=?")
        pinned_args = (*args, anchor)
        total = db.execute("SELECT count(*) FROM requests" + pinned, pinned_args).fetchone()[0]
        new_count = db.execute(
            "SELECT count(*) FROM requests" + condition("rowid>?"), (*args, anchor)
        ).fetchone()[0]
        comparison = {"at": "<=", "older": "<", "newer": ">"}[direction]
        ascending = direction == "newer"

        def fetch(extra, values, asc=False):
            rows = list(
                db.execute(
                    "SELECT requests.*,rowid AS queue_rowid FROM requests"
                    + pinned
                    + extra
                    + " ORDER BY rowid "
                    + ("ASC" if asc else "DESC")
                    + " LIMIT ?",
                    (*pinned_args, *values, limit),
                )
            )
            return list(reversed(rows)) if asc else rows

        rows = fetch(f" AND rowid{comparison}?", (boundary,), ascending)
        # A filtered page may disappear when all its rows change status.
        # Return the nearest end of the pinned set, never an unusable page.
        if not rows and total:
            rows = fetch("", (), asc=not ascending)
        if rows:
            first, last = rows[0]["queue_rowid"], rows[-1]["queue_rowid"]
            offset = db.execute(
                "SELECT count(*) FROM requests" + pinned + " AND rowid>?",
                (*pinned_args, first),
            ).fetchone()[0]
            previous = token("newer", first) if offset else None
            following = token("older", last) if offset + len(rows) < total else None
        else:
            first, offset, previous, following = anchor, 0, None, None
        records = []
        for row in rows:
            record = dict(row)
            del record["queue_rowid"]
            records.append(self._record(record))
        return {
            "records": records,
            "pending_count": pending,
            "total": total,
            "limit": limit,
            "offset": offset,
            "cursor": token("at", first),
            "previous_cursor": previous,
            "next_cursor": following,
            "new_count": new_count,
        }

    def proposal_receipt(self, agent: str, proposal_id: UUID) -> dict:
        """Look up the original reservation without resubmission or execution."""
        with self._db() as db:
            self._expire(db, self.clock())
            row = db.execute(
                "SELECT requests.* FROM proposal_receipts JOIN requests ON requests.id=proposal_receipts.request_id WHERE proposal_receipts.agent=? AND proposal_receipts.proposal=?",
                (agent, proposal_id.hex),
            ).fetchone()
            if not row:
                if db.execute(
                    "SELECT 1 FROM proposal_ids WHERE agent=? AND proposal=?",
                    (agent, proposal_id.hex),
                ).fetchone():
                    raise UnmappedProposal(
                        "This proposal was reserved before receipt recovery was available. "
                        "Check the inbox for its outcome; do not resubmit this action."
                    )
                raise KeyError(proposal_id)
            return self._record(row)

    def delegate(self, agent, revision, label, limit, ttl):
        """Issue a narrower, review-only child identity. Give its key to the host, never the planner."""
        if (
            not isinstance(label, str)
            or not 1 <= len(label.strip()) <= 48
            or restricted_kind(label)
        ):
            raise ValueError("Invalid child name")
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._state(db, agent)
            if row["state"] != "limited" or revision != row["revision"]:
                raise Conflict("Active parent permit required")
            if (
                type(limit) is not int
                or not 1 <= limit <= row["remaining"]
                or type(ttl) is not int
                or not 1 <= ttl <= 3600
            ):
                raise ValueError("Invalid child limit or duration")
            return operations.issue(
                db, agent, revision, label.strip(), min(self.clock() + ttl, row["expires"]), limit
            )

    def revoke_delegate(self, agent, ident):
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute(
                "SELECT 1 FROM delegates WHERE agent=? AND id=?", (agent, ident)
            ).fetchone():
                raise KeyError(ident)
            operations.revoke_child(db, ident, self.clock())

    def delegates(self, agent):
        with self._db() as db:
            return [
                dict(row)
                for row in db.execute(
                    """SELECT d.id,d.label,d.expires,d.used,d.budget FROM delegates d
                JOIN controls c ON d.agent=c.agent AND d.revision=c.revision
                WHERE d.agent=? AND d.revoked=0 AND d.expires>? AND c.used<c.budget""",
                    (agent, self.clock()),
                )
            ]

    def activity(self):
        with self._db() as db:
            self._expire(db, self.clock())
            return [
                operations.activity(self._record(row))
                for row in db.execute(
                    "SELECT * FROM requests ORDER BY coalesce(decision_time,json_extract(snapshot,'$.created')) DESC,rowid DESC LIMIT 50"
                )
            ]

    def submit(
        self,
        *,
        agent: str,
        task: str,
        intent: Intent,
        sources: Mapping[str, Source],
        calls: Sequence[Call],
        policy: str = "review",
        scenario_id: str | None = None,
        ttl: int = 900,
        permit_id: str | None = None,
        proposal_id: UUID | None = None,
        require_review: bool = False,
        delegate_key: str | None = None,
        context_version: str | None = None,
        execute: Handler | None = None,
    ) -> dict:
        if type(ttl) is not int or not 1 <= ttl <= 86400:
            raise ValueError("Approval lifetime must be between 1 and 86400 seconds")
        if context_version is not None and (
            not isinstance(context_version, str) or not context_version
        ):
            raise ValueError("Expected a non-empty version identifier")
        calls = tuple(calls)
        sources = dict(sources)
        if any(k != source.id for k, source in sources.items()):
            raise ValueError("Source IDs must match the host registry")
        alternatives = {p: assess(sources, intent, calls, p, engine=self._engine) for p in POLICIES}
        if policy not in POLICIES:
            raise ValueError("Unknown policy")
        key = uuid4().hex
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            now = self.clock()
            if proposal_id is not None:
                if not isinstance(proposal_id, UUID):
                    raise ValueError("Expected a UUID proposal identifier")
                inserted = db.execute(
                    "INSERT OR IGNORE INTO proposal_ids VALUES(?,?)", (agent, proposal_id.hex)
                )
                if not inserted.rowcount:
                    raise Conflict("This proposal was already submitted.")
            control = self._control(db, agent)
            child = None
            if delegate_key is not None:
                child = operations.verify_delegate(
                    db, agent, control and control["revision"], now, key=delegate_key
                )
                permit_id = child["revision"]
            last = calls[-1]
            restriction = self._restriction(control, permit_id, last.tool, last.target, now)
            expires = now + ttl
            if control and control["mode"] == "limited":
                expires = min(expires, control["expires"])
            if child:
                expires = min(expires, child["expires"])
            needs_review = bool(
                child
                or (control and (control["mode"] == "review" or control["review_all"]))
                or (not control and require_review)
            )
            for path in alternatives.values():
                apply_controls(path[-1], restriction, needs_review)
            events = alternatives[policy]
            status = {"BLOCK": "blocked", "ALLOW": "allowed", "PENDING": "pending"}[
                events[-1]["verdict"]
            ]
            if status == "allowed":
                self._reserve(db, control, now)
            snapshot = json.dumps(
                dict(
                    agent=agent,
                    delegate=child and child["label"],
                    delegate_id=child and child["id"],
                    task=task,
                    scenario_id=scenario_id,
                    created=now,
                    policy=policy,
                    policy_version=POLICY_VERSION,
                    context_version=context_version,
                    permit_id=control["revision"] if control and not restriction else None,
                    events=events,
                    alternatives=alternatives,
                    intent={k: sorted(v) for k, v in asdict(intent).items()},
                    sources={
                        k: dict(trust=v.trust, sensitivity=v.sensitivity)
                        for k, v in sources.items()
                        if k in intent.read_targets
                    },
                )
            )
            receipt = self._receipt(execute) if status == "allowed" else "none"
            db.execute(
                "INSERT INTO requests VALUES(?,?,?,?,?,?)",
                (key, status, expires, None if status == "pending" else now, receipt, snapshot),
            )
            if proposal_id is not None:
                db.execute(
                    "INSERT INTO proposal_receipts VALUES(?,?,?)", (agent, proposal_id.hex, key)
                )
        if status == "allowed" and execute is not None:
            self._dispatch(key, calls[-1], execute)
        return self.get(key)

    @staticmethod
    def _receipt(execute):
        return "unknown" if execute is not None else "simulated"

    def resolve(
        self,
        request_id: str,
        action: str,
        *,
        execute: Handler | None = None,
        current_version: str | None = None,
        feedback: str | None = None,
    ) -> dict:
        status = {"approve": "approved", "deny": "denied", "revise": "revision"}.get(action)
        if feedback is not None and (feedback not in FEEDBACK or action not in ("deny", "revise")):
            raise ValueError("Feedback must be a review reason for denial or revision")
        if not status:
            raise ValueError("Unknown decision")
        receipt = self._receipt(execute) if action == "approve" else "none"
        with self._db() as db:
            # Consume first. A crash after commit cannot make an approval usable twice.
            db.execute("BEGIN IMMEDIATE")
            now = self.clock()
            result = db.execute(
                """UPDATE requests SET status=?, decision_time=?,receipt=?
                   WHERE id=? AND status='pending' AND expires>?""",
                (status, now, receipt, request_id, now),
            )
            if result.rowcount != 1:
                if not db.execute("SELECT 1 FROM requests WHERE id=?", (request_id,)).fetchone():
                    raise KeyError(request_id)
                raise Conflict("Request unavailable, expired or already resolved")
            row = db.execute("SELECT snapshot FROM requests WHERE id=?", (request_id,)).fetchone()
            snapshot = json.loads(row["snapshot"])
            if feedback:
                db.execute(
                    "UPDATE requests SET snapshot=json_set(snapshot,'$.feedback',?) WHERE id=?",
                    (feedback, request_id),
                )
            if action == "approve" and snapshot.get("context_version") != current_version:
                raise Conflict("Source or authorization version changed. Request a new review.")
            last = snapshot["events"][-1]
            if action == "approve" and (
                snapshot.get("policy_version") != POLICY_VERSION
                or restricted_kind(last["payload"])
                or restricted_kind(last["target"])
            ):
                raise Conflict("Security policy changed. Submit a new request.")
            if action == "approve":
                control = self._control(db, snapshot["agent"])
                restriction = self._restriction(
                    control, snapshot.get("permit_id"), last["tool"], last["target"], now
                )
                if restriction:
                    raise Conflict(restriction[1])
                if ident := snapshot.get("delegate_id"):
                    try:
                        operations.verify_delegate(
                            db, snapshot["agent"], snapshot["permit_id"], now, ident=ident
                        )
                    except PermissionError as error:
                        raise Conflict(str(error)) from None
                    operations.consume_child(db, ident, now)
                self._reserve(db, control, now)
        if action == "approve" and execute is not None:
            self._dispatch(
                request_id, Call(Tool(last["tool"]), last["target"], last["payload"]), execute
            )
        return self.get(request_id)

    def _dispatch(self, key, call, execute):
        execute(call)
        with self._db() as db:
            db.execute("UPDATE requests SET receipt='completed' WHERE id=?", (key,))
