import json
import sqlite3
from contextlib import closing, contextmanager

import httpx
import pytest

from agentshield.audit_sink import AuditSink, AuditSinkError


class Service:
    def __init__(self, path):
        self.db_path = path
        self.tenant = "example"
        with self.transaction() as db:
            db.execute(
                "CREATE TABLE journal(seq INTEGER PRIMARY KEY, at INTEGER, id TEXT, actor TEXT, state TEXT)"
            )
            db.execute(
                "INSERT INTO journal VALUES (1, 123, '550e8400-e29b-41d4-a716-446655440000', 'private user', 'pending')"
            )

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.db_path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db


def test_acknowledged_events_are_durable_and_redacted(tmp_path, monkeypatch):
    service = Service(tmp_path / "outbox.sqlite3")
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        assert request.headers["authorization"] == "Bearer credential"
        assert b"private user" not in request.content
        assert seen[-1]["events"][0]["request_id"] == "550e8400-e29b-41d4-a716-446655440000"
        return httpx.Response(
            200, json={"acknowledged": [e["event_id"] for e in seen[-1]["events"]]}
        )

    original = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs)
    )
    sink = AuditSink(service, "https://collector.example/events", "credential")
    assert sink.pending() == 1
    assert sink.flush() == 1
    assert AuditSink(service, "https://collector.example/events", "credential").pending() == 0
    assert sink.flush() == 0
    with pytest.raises(AuditSinkError, match="differs"):
        AuditSink(service, "https://other.example/events", "credential")


def test_failed_ack_retries_same_ids(tmp_path, monkeypatch):
    service = Service(tmp_path / "outbox.sqlite3")
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"acknowledged": []})

    original = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs)
    )
    sink = AuditSink(service, "https://collector.example/events", "credential")
    for _ in range(2):
        with pytest.raises(AuditSinkError, match="acknowledgment"):
            sink.flush()
    assert seen[0] == seen[1]
    assert sink.pending() == 1


@pytest.mark.parametrize(
    "url", ["http://example.test", "https://user:pass@example.test", "https://example.test/?x=1"]
)
def test_rejects_unsafe_collector(tmp_path, url):
    with pytest.raises(AuditSinkError):
        AuditSink(Service(tmp_path / "outbox.sqlite3"), url, "credential")
