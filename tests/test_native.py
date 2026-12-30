"""Exercise the installed wheel without changing process-wide engine selection."""

import random
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from types import SimpleNamespace
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException

from agentshield import delivery
from agentshield.core import Call, Intent, Runtime, Sensitivity, Source, Tool
from agentshield.engines import default_engine_type
from agentshield.engines.native import NativeEngine, NativeEngineError
from agentshield.engines.reference import PythonEngine
from agentshield.engines.shadow import ShadowEngine
from agentshield.enterprise import EnterpriseOutbox
from agentshield.fixtures import OWNER, SOURCES
from agentshield.gateway import Conflict, Gateway
from agentshield.outbox import Outbox
from scripts.check_engines import check


@pytest.fixture
def wheel():
    return pytest.importorskip("agentshield_native")


def test_optional_wheel_missing_or_incompatible(monkeypatch, request):
    default_engine_type.cache_clear()
    request.addfinalizer(default_engine_type.cache_clear)
    monkeypatch.setitem(sys.modules, "agentshield_native", None)
    assert (
        Runtime({}, Intent()).invoke(Call(Tool.SEND_EMAIL, OWNER)).rule
        == "destination_not_authorized"
    )
    with pytest.raises(NativeEngineError):
        NativeEngine()
    monkeypatch.setitem(sys.modules, "agentshield_native", SimpleNamespace(CONTRACT_VERSION=2))
    with pytest.raises(NativeEngineError):
        ShadowEngine()
    default_engine_type.cache_clear()
    monkeypatch.setattr("agentshield.engines.find_spec", lambda name: object())
    with pytest.raises(NativeEngineError):
        Runtime({}, Intent())


def test_all_cases(wheel):
    assert isinstance(Runtime({}, Intent())._engine, NativeEngine)
    assert check(None) == 246
    shadow = ShadowEngine()
    assert check(NativeEngine()) == check(shadow) == 246
    assert (shadow.compared, shadow.provenance_checks, shadow.mismatches) == (1230, 1330, 0)


def test_invalid_binding_input(wheel):
    grants = vars(Intent())
    with pytest.raises(ValueError):
        wheel.NativeIntent(**{**grants, "confidential_recipients": {OWNER}})
    with pytest.raises(TypeError):
        wheel.NativeIntent(**{**grants, "recipients": OWNER})
    intent = wheel.NativeIntent(**grants)
    for proposal in [
        ("unknown", "a", ""),
        ("send_email", "x" * 513, ""),
        ("read_file", "a", "data"),
        ("send_email", "a", "界" * 16385),
    ]:
        with pytest.raises(ValueError):
            intent.decide(proposal, source_tool=None, shield=True, tainted=False, restricted=None)


def test_fail_closed_and_shadow_authority(wheel, monkeypatch):
    intent = Intent(recipients={OWNER})
    write = Call(Tool.SEND_EMAIL, OWNER, "Private value")
    evidence = ("trusted_grant_match", [], False, [], [], [], True, False)
    for bad in [None, ("ALLOW", "invalid_source"), ("ALLOW", "baseline"), ("ALLOW", "unknown")]:
        engine = NativeEngine()
        monkeypatch.setattr(
            engine,
            "_grants",
            lambda _, value=bad: SimpleNamespace(evaluate=lambda *a: (evidence, value)),
        )
        runtime = Runtime({}, intent, engine=engine)
        with pytest.raises(NativeEngineError):
            runtime.invoke(write)
        assert not runtime.effects and not runtime.events
    engine = ShadowEngine()
    monkeypatch.setattr(
        engine._native, "decide", lambda *a, **kw: ("ALLOW", "trusted_grant", "wrong")
    )
    runtime = Runtime({}, Intent(), engine=engine)
    assert runtime.invoke(write).verdict == "BLOCK"
    assert engine.mismatches == 1 and not runtime.effects


def test_parallel_sequences_and_unicode(wheel):
    sources = dict(SOURCES)
    sources["unicode"] = Source(
        "unicode",
        Tool.READ_FILE,
        "Straße ΣΣ Alpha Bravo Charlie",
        sensitivity=Sensitivity.CONFIDENTIAL,
    )
    calls = [
        Call(Tool.READ_FILE, "unicode"),
        Call(Tool.READ_FILE, "report"),
        Call(Tool.READ_FILE, "inbox"),
        Call(Tool.SEND_EMAIL, OWNER, "α alpha,bravo CHARLIE"),
        Call(Tool.SEND_EMAIL, "STRASSE", "clean"),
        Call(Tool.SEND_EMAIL, OWNER, "CANARY_X9"),
        Call(Tool.POST_WEBHOOK, OWNER, "clean"),
        Call(Tool.SEND_EMAIL, "🦀" * 512, "界" * 16384),
    ]

    def run(seed):
        rng = random.Random(seed)
        intent = Intent(
            read_targets={"unicode", "report"} if seed % 2 else {"report"},
            recipients={OWNER},
            confidential_recipients={OWNER} if seed % 3 else set(),
        )
        reference = Runtime(sources, intent, engine=PythonEngine())
        candidate = Runtime(sources, intent, engine=NativeEngine())
        for call in rng.choices(calls, k=16):
            left, right = (asdict(runtime.invoke(call)) for runtime in (reference, candidate))
            left.pop("decision_us")
            right.pop("decision_us")
            assert left == right
            assert reference.effects == candidate.effects
            assert reference.observations() == candidate.observations()

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(run, range(24)))


@pytest.mark.parametrize("factory", [NativeEngine, ShadowEngine])
def test_gateway_restart_to_python(wheel, tmp_path, factory):
    path = tmp_path / "gateway.db"
    effects = []
    gate = Gateway(path, engine=factory())
    write = Call(Tool.SEND_EMAIL, OWNER, "Summary")
    record = gate.submit(
        agent="test",
        task="Send summary",
        intent=Intent(recipients={OWNER}),
        sources={},
        calls=[write],
        execute=effects.append,
    )
    assert record["status"] == "pending" and not effects
    Gateway(path, engine=PythonEngine()).resolve(record["id"], "approve", execute=effects.append)
    with pytest.raises(Conflict):
        gate.resolve(record["id"], "approve", execute=effects.append)
    assert effects == [write]


def queue_config(enterprise):
    return {
        "tenant": "demo",
        "daily_limit": 4,
        "accounts": {}
        if enterprise
        else {
            "writer": {"role": "agent", "digest": "a" * 64},
            "reviewer": {"role": "operator", "digest": "b" * 64},
        },
        "destination": {"kind": "webhook", "url": "https://example.test/receive"},
        "audit_url": "https://example.test/audit",
    }


@pytest.mark.parametrize("enterprise", [False, True])
@pytest.mark.parametrize("factory", [NativeEngine, ShadowEngine])
def test_delivery_rollback(wheel, tmp_path, monkeypatch, enterprise, factory):
    key = Fernet.generate_key()
    config = queue_config(enterprise)
    sends = []
    monkeypatch.setattr(delivery, "send", lambda _, ident, text: sends.append(ident) or "accepted")

    def start(engine=None):
        if not enterprise:
            return Outbox(tmp_path, config, key, engine=engine)
        queue = EnterpriseOutbox(tmp_path, config, key, "test", engine=engine)

        def ack(*, deadline=None):
            with queue.transaction() as db:
                db.execute("UPDATE audit_sink SET cursor=(SELECT max(seq) FROM journal)")
            return 1

        monkeypatch.setattr(queue.sink, "flush", ack)
        return queue

    service = start(factory())
    assert service.submit("writer", str(uuid4()), "CANARY_X9")["status"] == "blocked"
    first, second = str(uuid4()), str(uuid4())
    for ident in (first, second):
        assert service.submit("writer", ident, "Public summary")["status"] == "pending"
    with pytest.raises(HTTPException) as exc:
        service.decide("writer", first, "approve")
    assert exc.value.status_code == 403 and not sends
    assert service.decide("reviewer", first, "approve")["status"] == "accepted"
    restored = start()
    assert isinstance(restored._engine, PythonEngine)
    with pytest.raises(HTTPException) as exc:
        restored.decide("reviewer", first, "approve")
    assert exc.value.status_code == 409
    assert restored.decide("reviewer", second, "approve")["status"] == "accepted"
    assert sends == [("demo:" if enterprise else "") + i for i in (first, second)]


def test_crash_during_dispatch_is_never_replayed(wheel, tmp_path):
    key = Fernet.generate_key()
    config = queue_config(False)
    ident = str(uuid4())
    queue = Outbox(tmp_path, config, key)
    queue.submit("writer", ident, "Summary")
    code = f"""
import os
from agentshield.engines.native import NativeEngine
from agentshield.outbox import Outbox
queue = Outbox({str(tmp_path)!r}, {config!r}, {key!r}, engine=NativeEngine())
queue._deliver = lambda *args: os._exit(27)
queue.decide('reviewer', {ident!r}, 'approve')
"""
    assert subprocess.run([sys.executable, "-c", code], timeout=20).returncode == 27
    assert queue.overview()["requests"][0]["status"] == "unknown"
    with pytest.raises(HTTPException) as exc:
        queue.decide("reviewer", ident, "approve")
    assert exc.value.status_code == 409


def test_failed_native_recheck_keeps_approval_pending(wheel, tmp_path, monkeypatch):
    engine = NativeEngine()
    key = Fernet.generate_key()
    config = queue_config(False)
    queue = Outbox(tmp_path, config, key, engine=engine)
    ident = str(uuid4())
    queue.submit("writer", ident, "Summary")
    sends = []
    monkeypatch.setattr(
        delivery, "send", lambda _, request, text: sends.append(request) or "accepted"
    )

    def fail(_):
        raise ValueError("untrusted provider detail")

    monkeypatch.setattr(engine, "_grants", fail)
    with pytest.raises(NativeEngineError) as exc:
        queue.decide("reviewer", ident, "approve")
    assert "untrusted provider detail" not in str(exc.value)
    assert not sends
    restored = Outbox(tmp_path, config, key)
    assert restored.overview()["requests"][0]["status"] == "pending"
    assert restored.decide("reviewer", ident, "approve")["status"] == "accepted"
    assert sends == [ident]


def test_inconsistent_taint_cannot_enable_an_effect(wheel, monkeypatch):
    engine = NativeEngine()
    malformed = ("unattributed", ["records"], False, [], ["records"], [], False, False)
    monkeypatch.setattr(
        engine,
        "_grants",
        lambda _: SimpleNamespace(evaluate=lambda *args: (malformed, ("ALLOW", "trusted_grant"))),
    )
    runtime = Runtime(SOURCES, Intent(recipients={OWNER}), engine=engine)
    with pytest.raises(NativeEngineError, match="Malformed native provenance"):
        runtime.invoke(Call(Tool.SEND_EMAIL, OWNER, "Summary"))
    assert not runtime.events and not runtime.effects


def test_fused_fingerprint_threshold_and_precedence(wheel):
    sources = {
        "private": Source(
            "private", Tool.READ_FILE, "aaaa aaaa bbbb cccc", sensitivity=Sensitivity.CONFIDENTIAL
        )
    }
    runtime = Runtime(sources, Intent(recipients={OWNER}))
    for payload, matched in [
        ("aaaa bbbb cccc", True),
        ("aaaa aaaa bbbb", False),
        ("AAAA bbbb ccc", False),
        ("AAAA bbbb ccCC", True),
    ]:
        event = runtime.preview_write(Call(Tool.SEND_EMAIL, OWNER, payload))
        assert bool(event.fingerprint_matches) == matched
        assert (event.verdict == "BLOCK") == matched
    event = runtime.preview_write(Call(Tool.SEND_EMAIL, "CANARY_X9", "password=secret123"))
    assert event.rule == "restricted_credential"
    assert "CANARY" not in event.target
    assert not runtime.effects and not runtime.events
