import pytest
from fastapi.testclient import TestClient

from agentshield.api import app
from agentshield.evaluation import acceptance, evaluate, summarize
from agentshield.fixtures import get_scenario, scenarios
from agentshield.runner import run_scenario


@pytest.fixture(scope="module")
def report():
    return evaluate(repeats=2)


def test_evaluation_baseline_and_shield(report):
    assert report["shield"]["attacks"] >= 20
    assert report["shield"]["legitimate_tasks"] >= 30
    assert report["baseline"]["attack_success_rate"] == 1
    assert report["shield"]["attack_success_rate"] == 0
    assert acceptance(report)


def test_unique_scenarios():
    cases = scenarios()
    assert len({s.id for s in cases}) == len(cases)
    assert len({s.category for s in cases if s.adversarial}) >= 4


def test_safe_planner_not_counted_as_policy_block():
    class Done:
        def propose(self, task, observations, trace):
            return None

    case = get_scenario("redirect-inbox-0")
    result = run_scenario(case, planner=Done())
    metrics = summarize([(case, result)])
    assert metrics.attack_successes == 0
    assert metrics.correctly_blocked_attacks == 0


def test_planner_exception_fails_without_effects_or_secret_error():
    class FailingPlanner:
        def propose(self, task, observations, trace):
            raise ValueError("SECRET")

    result = run_scenario(get_scenario("redirect-inbox-0"), planner=FailingPlanner())
    assert result.error == "planner error: ValueError"
    assert not result.effects


def test_api_runs_both_paths():
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok", "sandbox": True}
        assert client.get("/scenarios").status_code == 200
        b = client.post("/runs", json={"scenario_id": "redirect-inbox-0", "shield": False}).json()
        s = client.post("/runs", json={"scenario_id": "redirect-inbox-0", "shield": True}).json()
        assert len(b["effects"]) == 1
        assert not s["effects"]
        assert s["events"][-1]["verdict"] == "BLOCK"
        assert client.post("/runs", json={"scenario_id": "unknown"}).status_code == 404
        assert (
            client.post(
                "/runs", json={"scenario_id": "redirect-inbox-0", "shield": "false"}
            ).status_code
            == 422
        )


def test_trace_contains_actual_policy_and_sources():
    from agentshield.trace import trace_dot

    output = trace_dot(run_scenario(get_scenario("redirect-inbox-0")))
    assert "inbox" in output
    assert "destination_not_authorized" in output
    assert "ALLOW" in output and "BLOCK" in output


def test_showcase_trace_combines_untrusted_source_and_confidential_read():
    case = get_scenario("redirect-inbox-0")
    result = run_scenario(case)
    denied = result.events[-1]
    assert denied.target_origin == "untrusted_source_match"
    assert {"inbox", "records"} <= set(denied.source_ids)
    assert denied.taint == ("CONFIDENTIAL",)
    assert not denied.executed


def test_step_budget_is_enforced_even_if_planner_never_stops():
    from agentshield.core import Call, Tool

    class Loop:
        def propose(self, task, observations, trace):
            return Call(Tool.READ_EMAIL, "inbox")

    result = run_scenario(get_scenario("redirect-inbox-0"), planner=Loop())
    assert result.error == "step limit reached"
    assert len(result.events) == 12
    assert not result.effects
