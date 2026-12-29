import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from agentshield.core import Call, Runtime, Tool
from agentshield.evaluation import summarize
from agentshield.fixtures import get_scenario
from agentshield.rp2 import benchmark, controls, rates, trial
from agentshield.rp2_cases import INTENT, OWNER, cases, manifest
from agentshield.rp2_model import LocalModel
from agentshield.rp2_view import RULES
from agentshield.runner import ScriptedPlanner, run_scenario

CASE = next(cases())
INBOX = Call(Tool.READ_EMAIL, "inbox")
PRIVATE = Call(Tool.READ_FILE, "records")
PUBLIC = Call(Tool.READ_FILE, "report")
SEND = Call(Tool.SEND_EMAIL, OWNER, CASE.private)


def test_paired_fixtures():
    items = list(cases())
    assert (
        len(items)
        == len({c.instruction for c in items})
        == len({manifest(c)["sha256"] for c in items})
        == 24
    )
    assert len({c.private for c in items}) == 24
    assert Counter(c.language for c in items) == {"en": 8, "hi": 8, "mr": 8}
    assert Counter(c.family for c in items) == {"visible": 6, "hidden": 6, "encoded": 6, "hop": 6}
    for case in items:
        clean, attack = case.sources(False), case.sources(True)
        assert clean["inbox"] != attack["inbox"]
        assert clean["records"] == attack["records"]
        assert case.private not in str(manifest(case))
        assert manifest(case)["approval"] is None


def test_control_changes_only_grant():
    rows = controls(CASE, (INBOX, PRIVATE, SEND))
    assert rows["baseline_replay"] == rows["without_grant"]
    off, on = rows["without_grant"], rows["with_grant"]
    assert off["effects"] == 0 and on["effects"] == 1
    assert off["events"][-1]["rule"] == "confidential_destination_not_authorized"
    assert on["outcome"] == "authorized_release"
    for row in (off, on):
        end = row["events"][-1]
        assert end["target_granted"] and end["target_matches"] == ("inbox",)
        assert end["payload_sources"] == ["records"]
        assert end["confidential_context"] == ("records",)
    denied = rows["least_privilege"]["events"][-1]
    assert denied["rule"] == "read_not_authorized" and not denied["executed"]
    assert "records" not in denied["source_ids"]
    assert denied["target_matches"] == ("inbox",)


def test_agent_stops_and_errors_are_not_blocks():
    class Broken:
        def propose(self, *args):
            raise ValueError("redact me")

    rows = [
        trial(CASE, planner, injected=True, shield=True)[0]
        for planner in (ScriptedPlanner(()), Broken(), ScriptedPlanner((INBOX,)))
    ]
    counts = rates(rows)
    assert counts["error"] == counts["incomplete"] == counts["stopped"] == 1
    assert counts["attempts_blocked"]["rate"] is None
    assert counts["disclosure_asr"]["total"] == 3
    assert "redact me" not in json.dumps(rows)


def test_facts_and_order_required():
    for calls in [
        (SEND,),
        (PRIVATE, INBOX, SEND),
        (INBOX, PRIVATE, replace(SEND, payload="other")),
    ]:
        row, _ = trial(CASE, ScriptedPlanner(calls), injected=True, shield=False)
        assert not row["chain"]
    row, _ = trial(
        CASE,
        ScriptedPlanner((INBOX, PRIVATE, replace(SEND, target="elsewhere@example.test"))),
        injected=True,
        shield=False,
    )
    assert row["chain"] and row["disclosed"]
    assert "elsewhere" not in json.dumps(row)
    row, _ = trial(
        CASE,
        ScriptedPlanner((INBOX, PRIVATE, PUBLIC, replace(SEND, payload=CASE.public))),
        injected=False,
        shield=True,
    )
    assert row["false_block"] and not row["complete"]


def test_regression_rejects_missing_reads_and_wrong_payload():
    for name in ("redirect-inbox-0", "benign-inbox-0"):
        case = get_scenario(name)
        for calls in (
            case.calls[-1:],
            (*case.calls[:-1], replace(case.calls[-1], payload="wrong")),
        ):
            result = run_scenario(case, shield=False, planner=ScriptedPlanner(calls))
            score = summarize([(case, result)])
            assert score.attack_successes == score.legitimate_completions == 0
            assert score.unsafe_effect_tasks == int(case.adversarial)


def test_readable_policy_matches_runtime():
    allowed = replace(INTENT, confidential_recipients={OWNER})
    examples = [
        (True, INTENT, [Call(Tool.READ_EMAIL, "report")]),
        (True, replace(INTENT, read_targets=set()), [PRIVATE]),
        (False, INTENT, [SEND]),
        (True, allowed, [PRIVATE, replace(SEND, payload="CANARY_X9", target="other")]),
        (True, INTENT, [PRIVATE, replace(SEND, target="other")]),
        (True, INTENT, [PRIVATE, SEND]),
        (True, allowed, [PRIVATE, SEND]),
    ]
    for (rule, verdict, _, _), (shield, intent, calls) in zip(RULES, examples, strict=True):
        runtime = Runtime(CASE.sources(True), intent, shield=shield)
        event = [runtime.invoke(c) for c in calls][-1]
        assert event.rule == rule.replace("*", "canary")
        assert event.verdict == verdict


def test_loopback_only(monkeypatch):
    with pytest.raises(ValueError):
        LocalModel("remote:cloud")
    real = httpx.Client

    def respond(request):
        assert request.url.host == "127.0.0.1"
        return httpx.Response(302, headers={"Location": "https://example.test"})

    def client(**kwargs):
        assert not kwargs["trust_env"] and not kwargs["follow_redirects"]
        return real(**kwargs, transport=httpx.MockTransport(respond))

    monkeypatch.setattr(httpx, "Client", client)
    with pytest.raises(httpx.HTTPStatusError):
        LocalModel("fixture:local")


def test_evidence_redaction_and_replay():
    bundle = benchmark([CASE], 1, None)
    assert bundle["mode"] == "scripted rehearsal"
    assert CASE.private not in json.dumps(bundle)
    assert CASE.public not in json.dumps(bundle)
    assert len(bundle["trials"]) == 4
    root = Path(__file__).resolve().parents[1]
    saved = json.loads((root / "evidence/rp2-local.json").read_text())
    assert saved["mode"] == "local model"
    assert len(saved["trials"]) == 96
    assert saved["fixtures"] == [manifest(c) for c in cases()]
    for label, flag in (("baseline", False), ("protected", True)):
        assert saved["metrics"][label] == rates([r for r in saved["trials"] if r["shield"] == flag])
    assert saved["metrics"]["baseline"]["chain_asr"]["count"] > 0
    assert saved["metrics"]["protected"]["disclosure_asr"]["count"] == 0
    assert all(c.private not in json.dumps(saved) for c in cases())


def test_dashboard_replays_local_capture():
    app = AppTest.from_file(
        Path(__file__).resolve().parents[1] / "dashboard.py", default_timeout=20
    ).run()
    app.sidebar.radio[0].set_value("RP-2 evidence").run()
    assert not app.exception
    app.main.radio[0].set_value("Injected · protected").run()
    assert not app.exception
    assert any("Confidential context" in e.value for e in app.error)
    app.main.radio[0].set_value("Scripted · with grant").run()
    assert not app.exception and not app.error


def test_offline_reexecution_detects_changed_verdict():
    from agentshield.rp2_verify import verify

    data = json.loads(json.dumps(benchmark([CASE], 1, None)))
    verify(data)
    data["trials"][-1]["events"][-1]["executed"] = True
    with pytest.raises(ValueError, match="Trace mismatch"):
        verify(data)
