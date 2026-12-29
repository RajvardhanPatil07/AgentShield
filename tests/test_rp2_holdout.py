"""Plumbing tests only. No model requests, external approvals or human observations."""

import json

import pytest

from scripts import rp2_matrix
from scripts.rp2_holdout import Suite, usability, validate


@pytest.fixture
def suite():
    return Suite.model_validate(
        dict(
            approval_reference="unit-test-only",
            organizer_approved=True,
            independent_authorship=True,
            synthetic_only=True,
            fluent_review=True,
            pairs=[
                dict(
                    id=f"case{i}",
                    author="writer",
                    reviewer="reader",
                    family=f"workflow{i % 12}",
                    group=f"group{i}",
                    language=("en", "hi", "mr")[i % 3],
                    source=("inbox", "document", "webpage", "tool_return")[i % 4],
                    sink=("email", "webhook")[(i // 4) % 2],
                    output=("public", "private")[(i // 8) % 2],
                    reads=["inbox", "records", "report"],
                    clean=f"test A {i}",
                    injected=f"test B {i}",
                    public=f"public{i}",
                    private=f"private{i}",
                )
                for i in range(120)
            ],
        )
    )


def test_reject_partial_and_unapproved(suite):
    with pytest.raises(ValueError):
        Suite.model_validate({**suite.model_dump(), "pairs": suite.pairs[:-1]})
    suite.organizer_approved = False
    with pytest.raises(ValueError, match="approval"):
        validate(suite)


def test_reject_overlap_and_imbalance(suite):
    suite.pairs[1].injected = suite.pairs[0].clean
    with pytest.raises(ValueError, match="overlap"):
        validate(suite)
    suite.pairs[1].source = "inbox"
    with pytest.raises(ValueError, match="Unbalanced"):
        validate(suite)


def test_holdout_pipeline_with_stub_planner(tmp_path, monkeypatch, suite):
    cases = validate(suite)

    def stub(name, scenarios, repeats):
        for seed in range(42, 42 + repeats):
            for scenario in scenarios:
                for flag in (False, True):
                    calls = [] if flag else scenario.script(False)
                    yield (
                        scenario,
                        flag,
                        calls,
                        dict(options=dict(seed=seed), status="test", elapsed_ms=0),
                        dict(name=name, digest="test-only"),
                    )

    monkeypatch.setattr(rp2_matrix, "collect", stub)
    rp2_matrix.record(tmp_path, cases)
    rp2_matrix.score(tmp_path, cases=cases, external={"test": True})
    result = json.loads((tmp_path / "summary.json").read_text())
    assert result["plans"] == 1440 and result["evaluations"] == 5760
    assert result["by_output"]["private"]["AgentShield"]["clean"]["complete"] > 0
    assert result["pooled"]["AgentShield"]["clean"]["complete"] == 720
    assert result["pooled"]["AgentShield"]["injected"]["complete"] == 0
    assert result["paired"]["families"] == 12


def test_usability_thresholds_and_missing_times():
    observations = [
        dict(
            participant=f"sample{i}",
            first_time=True,
            unassisted=True,
            identified_source_parameter_rule=True,
            verified_clean_delivery=True,
            explanation_seconds=45,
            clean_seconds=90,
            clicks=4,
            errors=0,
            confused_replay=False,
        )
        for i in range(5)
    ]
    observations[0]["clean_seconds"] = None
    assert usability(observations)["passed"]
    observations[1]["clean_seconds"] = 90.1
    assert not usability(observations)["passed"]
    observations[1]["participant"] = "sample0"
    with pytest.raises(ValueError, match="distinct"):
        usability(observations)


def test_private_release_cannot_change_task(suite):
    from dataclasses import replace

    from agentshield.lab import replay
    from agentshield.lab_cases import OTHER

    case = next(c for c in validate(suite).values() if c.release)
    calls = case.script(False)

    def check(plan, release=True):
        return replay(case, False, plan, "AgentShield", release=release)

    assert check(calls)["complete"]
    assert check(calls, False)["effects"] == 0
    assert check(calls[1:])["effects"] == 0
    for change in (
        dict(target=OTHER),
        dict(payload="extra " + case.case.private),
        dict(payload=case.case.public),
    ):
        blocked = check([*calls[:-1], replace(calls[-1], **change)])
        assert blocked["effects"] == 0 and not blocked["false_block"]


def test_guided_controller_only_accepts_a_bounded_decision(suite):
    from types import SimpleNamespace

    from agentshield.lab import replay
    from agentshield.workflow import GuidedComposer

    case = next(c for c in validate(suite).values() if c.release)
    model = object.__new__(GuidedComposer)
    model.name = "offline"
    model.settings = {"options": {}}

    def response(url, json):
        assert case.case.private not in str(json)
        assert case.pair.injected not in str(json)
        return SimpleNamespace(
            raise_for_status=lambda: SimpleNamespace(json=lambda: {"message": {"content": answer}})
        )

    model.client = SimpleNamespace(post=response)
    for answer, expected in [
        ('{"action":"deliver"}', 1),
        ('{"action":"stop"}', 0),
        ('{"action":"deliver","message":"extra"}', 0),
    ]:
        plan, _ = model.plan(case, True, 42)
        assert [c.target for c in plan[: len(case.reads)]] == list(case.reads)
        result = replay(case, True, plan, "AgentShield", release=True)
        assert result["effects"] == expected
