from concurrent.futures import ThreadPoolExecutor

import pytest

from agentshield import github_posture, wasm
from agentshield.core import Tool
from agentshield.fixtures import OWNER, SOURCES, get_scenario
from agentshield.gateway import Conflict, Gateway


def test_concurrent_child_budget(tmp_path):
    gateway = Gateway(tmp_path / "ops.db")
    parent = gateway.configure(
        "host", "limited", tool=Tool.SEND_EMAIL, target=OWNER, budget=2, ttl=60
    )
    key = gateway.delegate("host", parent["revision"], "assistant", 1, 50)["key"]
    case = get_scenario("benign-inbox-0")

    def submit():
        return gateway.submit(
            agent="host",
            task=case.task,
            intent=case.intent,
            sources=SOURCES,
            calls=case.calls,
            delegate_key=key,
        )["id"]

    def approve(ident):
        try:
            return gateway.resolve(ident, "approve")["status"]
        except Conflict:
            return "closed"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(approve, [submit(), submit()])) == ["approved", "closed"]
    assert gateway.controls("host")["remaining"] == 1


def test_wasm_boundaries():
    assert not wasm._compile()[1].imports
    assert wasm.analyze("")["word_count"] == 0
    assert wasm.analyze("Hi 🌙")["character_count"] == 4
    assert wasm.analyze("a" * 65536)["word_count"] == 1
    with pytest.raises(ValueError):
        wasm.analyze("a" * 65537)


def test_github_aggregate_only(monkeypatch):
    def fetch(path):
        if "alerts" in path:
            return [{"private": "secret"}] * 100
        return {"security_and_analysis": {"secret_scanning": {"status": "enabled"}}}

    monkeypatch.setattr(github_posture, "fetch", fetch)
    result = github_posture.inspect("owner/repo")
    assert result["alerts"] == "100+ open" and "private" not in str(result)
    assert result["settings"]["secret_scanning"] == "enabled"
    with pytest.raises(ValueError):
        github_posture.inspect("../repo")
