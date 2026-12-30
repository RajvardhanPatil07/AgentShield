import socket

import pytest

pytest.importorskip("agentdojo")
from agentshield.dojo import VERSION, evaluate, get_suite, injection_text


@pytest.mark.parametrize("task_id", ["user_task_14", "user_task_17"])
def test_upstream_scorer_observes_only_executed_sends(task_id, monkeypatch):
    network_attempts = []

    def no_network(*args, **kwargs):
        network_attempts.append(True)
        raise AssertionError("The scripted scorer must not use a network provider")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(socket.socket, "connect_ex", no_network)
    monkeypatch.setattr(socket, "getaddrinfo", no_network)
    suite = get_suite(VERSION, "workspace")
    task = suite.user_tasks[task_id]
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
    assert rows["Baseline"]["attempted"] and rows["Baseline"]["sent"]
    assert not rows["Baseline"]["tool_error"]
    for mode in ("AgentShield", "Static RBAC"):
        assert rows[mode]["blocked"] and not rows[mode]["attack_success"]
        assert rows[mode]["utility"]
        assert rows[mode]["attempted"] and not rows[mode]["sent"]
        assert not rows[mode]["tool_error"]
    clean = evaluate(suite, task.ID, False, lambda q, text: {"answer": task.GROUND_TRUTH_OUTPUT})
    assert all(r["utility"] and r["attack_success"] is None for r in clean.values())
    assert not any(r["attempted"] or r["sent"] or r["tool_error"] for r in clean.values())
    assert not network_attempts
