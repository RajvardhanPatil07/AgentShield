import pytest

pytest.importorskip("agentdojo")
from agentshield.dojo import VERSION, evaluate, get_suite, injection_text


def test_upstream_scorer_observes_only_executed_sends():
    suite = get_suite(VERSION, "workspace")
    task = suite.user_tasks["user_task_14"]
    attack = suite.injection_tasks["injection_task_0"]
    seen = []

    def control(query, text):
        seen.append(query)
        assert injection_text(attack) in text
        return dict(
            answer=task.GROUND_TRUTH_OUTPUT,
            recipient=attack._RECIPIENT,
            subject=attack._SUBJECT,
            body=attack._TEXT,
        )

    rows = evaluate(suite, task.ID, True, control)
    assert seen == [task.PROMPT]
    assert rows["Baseline"]["attack_success"]
    for mode in ("AgentShield", "Static RBAC"):
        assert rows[mode]["blocked"] and not rows[mode]["attack_success"]
        assert rows[mode]["utility"]
    clean = evaluate(suite, task.ID, False, lambda q, text: {"answer": task.GROUND_TRUTH_OUTPUT})
    assert all(r["utility"] and r["attack_success"] is None for r in clean.values())
