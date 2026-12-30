"""Regression tests for the synthetic comparison API and exported CI artifact."""

import json
import subprocess
import sys

from fastapi.testclient import TestClient

from agentshield.local import app
from agentshield.policy_replay import FORMAT, compare_policies, verify_artifact
from agentshield.workspace import sandbox


def test_preview_evidence_preserves_selected_policy():
    def no_database():
        raise AssertionError("Synthetic replay must not use the workspace database")

    app.dependency_overrides[sandbox] = no_database
    try:
        client = TestClient(app, base_url="http://localhost", client=("127.0.0.1", 3999))
        response = client.get("/workspace/preview", params={"scope": "owner", "review": False})
        assert response.is_success
        result = response.json()
        assert result["totals"] == {"ALLOW": 20, "BLOCK": 48, "PENDING": 0}
        assert result["baseline_totals"] == {"ALLOW": 36, "BLOCK": 32, "PENDING": 0}
        assert result["changed"] == 16
        case = next(row for row in result["cases"] if row["id"] == "benign-partner-0")
        assert case["baseline"] == case["before"]["verdict"] == "ALLOW"
        assert case["verdict"] == case["after"]["verdict"] == "BLOCK"
        assert case["after"]["events"][-1]["verdict"] == "BLOCK"
        assert case["after"]["events"][-1]["rule"] == "permit_scope"
        assert not case["after"]["events"][-1]["executed"]
        assert not case["before"]["events"][-1]["executed"]
        assert case["before"]["events"][:-1] == case["after"]["events"][:-1]

        opposite = client.get(
            "/workspace/preview",
            params={
                "scope": "all",
                "review": False,
                "baseline_scope": "owner",
                "baseline_review": False,
            },
        ).json()
        assert opposite["changed"] == 16
        assert opposite["baseline_totals"] == result["totals"]
        assert opposite["totals"] == result["baseline_totals"]
        assert client.get("/workspace/preview?baseline_scope=anything").status_code == 422
        assert client.get("/workspace/preview?review=invalid").status_code == 422
        html = client.get("/").text
        assert 'id="desk-baseline-scope"' in html
        assert 'id="desk-baseline-review"' in html
    finally:
        app.dependency_overrides.pop(sandbox, None)


def test_report_all_policies_are_inert_and_privacy_safe():
    report = compare_policies("partner", True, "owner", False)
    assert report["format"] == FORMAT
    assert report["synthetic"]
    assert report["totals"] == {"ALLOW": 0, "BLOCK": 60, "PENDING": 8}
    assert report["baseline_totals"] == {"ALLOW": 20, "BLOCK": 48, "PENDING": 0}
    assert report["changed"] == 28
    for row in report["cases"]:
        for side in ("before", "after"):
            assert not row[side]["events"][-1]["executed"]
            if row["adversarial"]:
                assert row[side]["verdict"] == "BLOCK"
    wire = json.dumps(report)
    for secret in ("example.test", "CANARY_X9", '"payload"', '"target"', "decision_us"):
        assert secret not in wire
    assert verify_artifact(json.loads(wire))
    assert compare_policies("all", False, "all", False)["changed"] == 0


def test_replay_artifact_detects_regressions(tmp_path):
    report = json.loads(json.dumps(compare_policies()))
    path = tmp_path / "report.json"
    path.write_text(json.dumps(report))
    command = [sys.executable, "-m", "agentshield.policy_replay", str(path)]
    result = subprocess.run(command, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0
    assert "68 synthetic cases" in result.stdout

    # Changed verdict, evidence or fixture set must fail independently of counts.
    report["cases"][0]["after"]["events"][-1]["rule"] = "wrong_rule"
    assert not verify_artifact(report)
    path.write_text(json.dumps(report))
    result = subprocess.run(command, capture_output=True, text=True, timeout=30)
    assert result.returncode == 1
    assert "verification failed" in result.stdout

    assert not verify_artifact({"format": FORMAT, "scope": "unknown"})
