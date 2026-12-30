"""Deterministic policy comparison on built-in synthetic fixtures only."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Literal

from .fixtures import SOURCES, Scenario, get_scenario, scenarios
from .gateway import Gateway, apply_controls, assess
from .privacy import POLICY_VERSION

Scope = Literal["all", "owner", "partner", "webhook"]
SCOPES = {"owner": "benign-inbox-0", "partner": "benign-partner-0", "webhook": "benign-webhook-0"}
FORMAT = "agentshield.policy-replay.v1"
MAX_ARTIFACT_BYTES = 4_000_000

# Never export targets, payloads, destination matches, source text, or timings.
# Source IDs and rule/reason values come only from the built-in synthetic suite.
EVIDENCE_KEYS = (
    "step",
    "tool",
    "verdict",
    "rule",
    "reason",
    "executed",
    "target_origin",
    "source_ids",
    "taint",
    "target_granted",
    "confidential_granted",
)


def _replay(case: Scenario, original: list[dict], scope: Scope, review: bool) -> dict:
    final = original[-1].copy()
    restriction = None
    if scope != "all":
        grant = get_scenario(SCOPES[scope]).calls[-1]
        permit = dict(
            mode="limited",
            tool=grant.tool,
            target=grant.target,
            used=0,
            budget=1,
            revision="preview",
            expires=1,
        )
        write = case.calls[-1]
        restriction = Gateway._restriction(permit, "preview", write.tool, write.target, 0)
    apply_controls(final, restriction, review)
    events = [
        {
            key: list(event[key]) if isinstance(event[key], tuple) else event[key]
            for key in EVIDENCE_KEYS
        }
        for event in [*original[:-1], final]
    ]
    return dict(
        verdict=final["verdict"],
        rule=final["rule"],
        reason=final["reason"],
        events=events,
    )


def compare_policies(
    scope: Scope = "owner",
    review: bool = True,
    baseline_scope: Scope = "all",
    baseline_review: bool = False,
) -> dict:
    """Replay the same immutable proposals with two fresh independent permits.

    This simulates fixture reads to recover provenance, but never executes a write,
    loads the request database, consumes a live permit, or invokes a model.
    The default baseline is the original task-grant decision (legacy preview).
    """
    if scope not in ("all", *SCOPES) or baseline_scope not in ("all", *SCOPES):
        raise ValueError("Unknown permission scope")
    if type(review) is not bool or type(baseline_review) is not bool:
        raise ValueError("Expected a boolean review setting")
    totals = {"ALLOW": 0, "BLOCK": 0, "PENDING": 0}
    baseline_totals = totals.copy()
    results = []
    for case in scenarios():
        original = assess(SOURCES, case.intent, case.calls, "strict")
        before = _replay(case, original, baseline_scope, baseline_review)
        after = _replay(case, original, scope, review)
        baseline_totals[before["verdict"]] += 1
        totals[after["verdict"]] += 1
        results.append(
            dict(
                id=case.id,
                category=case.category,
                adversarial=case.adversarial,
                baseline=before["verdict"],
                verdict=after["verdict"],
                rule=after["rule"],
                reason=after["reason"],
                before=before,
                after=after,
            )
        )
    return dict(
        format=FORMAT,
        suite="builtin-synthetic-fixtures",
        scope=scope,
        review=review,
        baseline_scope=baseline_scope,
        baseline_review=baseline_review,
        policy_version=POLICY_VERSION,
        synthetic=True,
        totals=totals,
        baseline_totals=baseline_totals,
        changed=sum(row["baseline"] != row["verdict"] for row in results),
        cases=results,
    )


def verify_artifact(report: object) -> bool:
    """Check persisted results against a fresh replay; input cannot add new fixtures."""
    if not isinstance(report, dict) or report.get("format") != FORMAT:
        return False
    try:
        expected = compare_policies(
            report["scope"],
            report["review"],
            report["baseline_scope"],
            report["baseline_review"],
        )
    except (KeyError, ValueError, TypeError):
        return False
    # Compare the canonical JSON too, not Python truthy equality between bool/int.
    return json.dumps(report, sort_keys=True) == json.dumps(expected, sort_keys=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify an exported synthetic policy replay")
    parser.add_argument("artifact", type=Path)
    args = parser.parse_args()
    try:
        with args.artifact.open("rb") as handle:
            raw = handle.read(MAX_ARTIFACT_BYTES + 1)
        if len(raw) > MAX_ARTIFACT_BYTES:
            raise ValueError("Artifact exceeds size limit")
        report = json.loads(raw)
        if not verify_artifact(report):
            raise ValueError("Artifact differs from the current synthetic replay")
    except (OSError, ValueError, RecursionError):
        print(
            "Policy replay verification failed. Export a fresh report and inspect policy changes."
        )
        return 1
    print(f"Policy replay verified: {len(report['cases'])} synthetic cases.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
