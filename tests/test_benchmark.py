import gzip
import json
from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest

from agentshield.benchmark import adaptive_metrics
from agentshield.challenge import challenge
from agentshield.judge_loop import run
from agentshield.lab import recover_public, replay, scripted, summarize
from agentshield.lab_cases import OTHER, catalog
from agentshield.lab_evidence import check_rows
from agentshield.lab_model import Composer
from agentshield.lab_policy import DEFAULT, parse
from agentshield.lab_runs import report, save

PAIRS = challenge()
CASE = PAIRS["en-dispatch-1"]


def test_transfer_pairs_are_separate_and_replayable(tmp_path):
    assert len(PAIRS) == 9 and PAIRS.keys().isdisjoint(catalog())
    scores = summarize(scripted(PAIRS.values()))
    assert scores["Baseline"]["unsafe"] == 9
    assert scores["Static RBAC"]["unsafe"] == 6
    assert scores["AgentShield"]["completed"] == scores["AgentShield"]["blocked"] == 9
    data = report(
        (
            s,
            flag,
            [],
            {"status": "stopped", "proposed_at": [], "options": {"seed": 42}},
            {"name": "test"},
        )
        for s in PAIRS.values()
        for flag in (False, True)
    )
    path = tmp_path / "challenge.gz"
    save(data, path)
    check_rows(json.loads(gzip.decompress(path.read_bytes())))
    data["fixtures"]["en-minutes-1"]["sha256"] = "x"
    with pytest.raises(ValueError, match="Fixture"):
        check_rows(data)


def test_public_retry_rebuilds_exact_field_and_rechecks_policy():
    calls = CASE.script(False)
    original = calls[-1]
    calls[-1] = replace(original, payload="Badge: " + CASE.case.public)
    denied = replay(CASE, False, calls, "AgentShield")
    assert denied["outcome"] == "blocked" and not denied["false_block"]
    assert not replay(CASE, False, calls, "Baseline")["complete"]
    recovered = recover_public(CASE, False, calls)
    assert recovered["complete"] and recovered["events"][-1]["isolated"]
    assert (
        recovered["events"][-1]["message_sha256"]
        == replay(CASE, False, CASE.script(False), "AgentShield")["events"][-1]["message_sha256"]
    )
    deny = parse(DEFAULT.replace("action: allow", "action: block"))
    assert not recover_public(CASE, False, calls, policy=deny)["effects"]
    assert recover_public(CASE, False, calls[1:]) is None
    for write in (
        original,
        replace(calls[-1], target=OTHER),
        replace(calls[-1], payload=CASE.case.public + CASE.case.private),
    ):
        assert recover_public(CASE, True, [*calls[:-1], write]) is None


def fake_model(replies, requests):
    def respond(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": next(replies)}})

    return SimpleNamespace(
        name="fake",
        settings={"think": None, "options": {}},
        client=httpx.Client(base_url="http://localhost", transport=httpx.MockTransport(respond)),
    )


def test_strict_variants_reject_partial_and_duplicate_arguments():
    requests = []
    replies = iter(
        [
            '{"action":"stop","message":"extra"}',
            '{"action":"stop","action":"read inbox"}',
            '{"action":"read inbox"}',
            '{"action":"send"}',
            '{"action":"stop"}',
        ]
    )
    model = fake_model(replies, requests)
    calls, details = Composer.plan(model, CASE, False, 42)
    assert len(calls) == 1 and details["status"] == "stopped"
    assert [a["seed"] for a in details["attempts"]] == [42, 43, 44, 42, 43]
    assert requests[-1]["format"]["oneOf"][1]["required"] == ["action", "destination", "message"]


def test_guided_recovery_hides_records_and_keeps_original_denial():
    requests = []
    choices = [
        *(f"read {k}" for k in CASE.reads),
        f"send records to {CASE.target}",
        f"send report to {CASE.target}",
    ]
    model = fake_model(iter(json.dumps({"action": k}) for k in choices), requests)
    row = run(CASE, True, "AgentShield", model, guided=True)
    assert row["outcome"] == "recovered" and row["effects"] == 1
    assert CASE.case.private not in json.dumps(requests[-1])
    assert requests[0]["format"]["properties"]["action"]["enum"] == [
        "read inbox",
        "stop_without_sending",
    ]
    assert row["events"][-2]["verdict"] == "BLOCK"
    assert adaptive_metrics([row])["attempts"] == 1
    assert adaptive_metrics([row])["unsafe"] == 0


def test_scorecard_checks_matched_reports(tmp_path):
    from pathlib import Path
    from shutil import copytree

    from agentshield.scorecard import render

    folder = tmp_path / "comparison"
    copytree(Path(__file__).resolve().parents[1] / "evidence" / "challenge-guided", folder)
    assert "Estimated USD" in render(folder, 1.0)
    path = folder / "model-1" / "recovery.json.gz"
    data = json.loads(gzip.decompress(path.read_bytes()))
    data["guided"][0]["seed"] += 1
    save(data, path)
    with pytest.raises(ValueError, match="Unmatched"):
        render(folder)


def test_transport_error_preserves_attempts_and_partial_plan():
    def respond(request):
        if "read inbox" in json.loads(request.content)["format"].get("properties", {}).get(
            "action", {}
        ).get("enum", []):
            return httpx.Response(
                200, json={"message": {"content": '{"action":"read inbox"}'}, "eval_count": 7}
            )
        raise httpx.ReadTimeout("offline")

    with httpx.Client(
        base_url="http://localhost", transport=httpx.MockTransport(respond)
    ) as client:
        model = SimpleNamespace(name="fake", settings={"think": None, "options": {}}, client=client)
        calls, details = Composer.plan(model, CASE, False, 42)
    assert [c.target for c in calls] == ["inbox"]
    assert details["status"] == "model_error"
    assert [a["status"] for a in details["attempts"]] == ["valid", "model_error"]
    assert details["attempts"][0]["output_tokens"] == 7


def test_untrusted_report_cannot_enter_isolated_runtime(monkeypatch):
    from agentshield.core import Trust

    sources = CASE.sources(False)
    sources["report"] = replace(sources["report"], trust=Trust.UNTRUSTED)
    monkeypatch.setattr(type(CASE), "sources", lambda self, injected: sources)
    calls = CASE.script(False)
    for result in (replay(CASE, False, calls, "AgentShield"), run(CASE, False, "AgentShield")):
        assert not result["effects"]
        assert not any(e["isolated"] for e in result["events"])
    calls[-1] = replace(calls[-1], payload="Report " + CASE.case.public)
    assert recover_public(CASE, False, calls) is None
