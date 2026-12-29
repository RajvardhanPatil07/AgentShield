"""Compare every deterministic input, decision and observable effect with the v1 baseline."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from agentshield.core import Call, Intent, Runtime, Tool, Verdict
from agentshield.engines.reference import PythonEngine
from agentshield.fixtures import OWNER, SOURCES
from agentshield.lab_policy import STANDARD, LabRuntime
from agentshield.outbox import Outbox
from scripts.engine_contracts import records

CASES = Path(__file__).parent / "contracts/v1/cases.jsonl"


def compare_records(expected, actual):
    for before, after in zip(expected, actual, strict=True):
        assert before == after, before["id"]


def test_reference_corpus():
    with CASES.open(encoding="utf-8") as stream:
        compare_records(map(json.loads, stream), records(PythonEngine()))


def test_changed_verdict_fails_comparison():
    with CASES.open(encoding="utf-8") as stream:
        line = next(stream)
    expected = json.loads(line)
    changed = json.loads(line)
    event = changed["steps"][0]["event"]
    event["verdict"] = "BLOCK" if event["verdict"] == "ALLOW" else "ALLOW"
    with pytest.raises(AssertionError, match=expected["id"]):
        compare_records([expected], [changed])


def test_reference_invariants():
    cases = {case["id"]: case for case in records()}
    assert len(cases) == 246
    for name, verdict in (("tainted", "BLOCK"), ("release", "ALLOW")):
        read, preview = cases[f"preview/{name}"]["steps"]
        assert preview["event"]["verdict"] == verdict
        assert not preview["event"]["executed"]
        for field in ("observations", "effects", "history_size"):
            assert preview[field] == read[field]
    denied, write = cases["runtime/denied-read"]["steps"]
    assert denied["observations"] == [] and not denied["event"]["executed"]
    assert write["event"]["taint"] == []
    assert cases["runtime/precedence"]["steps"][0]["event"]["rule"] == "restricted_canary"
    assert cases["runtime/fingerprint"]["steps"][0]["event"]["verdict"] == "BLOCK"
    assert cases["gateway/review"]["events"][-1]["verdict"] == "PENDING"
    assert cases["gateway/read_only"]["events"][-1]["verdict"] == "BLOCK"
    assert cases["gateway/strict"]["events"][-1]["rule"] == "invalid_history"
    lab = cases["lab/deny"]["results"]["AgentShield"]
    assert lab["events"][-1]["rule"] == "policy_denied" and lab["effects"] == 0


def test_engine_is_session_scoped_and_receives_immutable_history():
    class InspectEngine(PythonEngine):
        def provenance(self, call, intent, sources, observed):
            with pytest.raises(TypeError):
                sources["report"] = sources["records"]
            assert isinstance(observed, tuple)
            assert [s.id for s in observed] == ([] if call.tool == Tool.READ_FILE else ["report"])
            return super().provenance(call, intent, sources, observed)

        def decide(self, call, intent, **context):
            if call.tool == Tool.SEND_EMAIL:
                assert context["restricted"] == "canary"
                return Verdict.BLOCK, "test_denial", "Denied by injected engine"
            return super().decide(call, intent, **context)

    grants = Intent(read_targets={"report"}, recipients={OWNER})
    runtime = Runtime(SOURCES, grants, engine=InspectEngine())
    runtime.invoke(Call(Tool.READ_FILE, "report"))
    write = Call(Tool.SEND_EMAIL, OWNER, "CANARY_X9")
    assert runtime.preview_write(write).rule == "test_denial"
    assert runtime.invoke(write).rule == "test_denial"
    assert not runtime.effects and len(runtime.events) == 2
    assert Runtime(SOURCES, grants).preview_write(write).rule == "restricted_canary"


def test_engine_failure_never_retries_or_executes():
    class BrokenEngine(PythonEngine):
        def decide(self, *args, **kwargs):
            raise RuntimeError("engine failed")

    runtime = Runtime({}, Intent(recipients={OWNER}), engine=BrokenEngine())
    with pytest.raises(RuntimeError, match="engine failed"):
        runtime.invoke(Call(Tool.SEND_EMAIL, OWNER, "Public update"))
    assert not runtime.effects and not runtime.events


def test_lab_policy_cannot_override_injected_denial():
    class DenyEngine(PythonEngine):
        def decide(self, *args, **kwargs):
            return Verdict.BLOCK, "test_denial", "Denied by injected engine"

    runtime = LabRuntime(
        {}, Intent(recipients={OWNER}), "AgentShield", STANDARD, engine=DenyEngine()
    )
    event = runtime.invoke(Call(Tool.SEND_EMAIL, OWNER, "Public update"))
    assert runtime.matched == "allow-approved-public"
    assert event.rule == "test_denial" and not runtime.effects


def test_outbox_respects_explicit_python_preview(monkeypatch):
    calls = []
    original = PythonEngine.decide

    def record(self, call, intent, **context):
        calls.append(call)
        return original(self, call, intent, **context)

    monkeypatch.setattr(PythonEngine, "decide", record)
    queue = SimpleNamespace(_engine=PythonEngine(), destination={"kind": "email"}, target=OWNER)
    assert Outbox.evaluate(queue, "Public update") == (True, "trusted_grant")
    assert calls == [Call(Tool.SEND_EMAIL, OWNER, "Public update")]
