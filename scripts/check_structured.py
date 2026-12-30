"""Exploratory paired replay on previously published RP-2 tasks."""

import json
from pathlib import Path

from agentshield.core import Call, Tool
from agentshield.structured import StructuredComposer
from scripts.rp2_holdout import Suite, validate
from scripts.rp2_matrix import verify


def main():
    root = Path("docs/benchmarks/rp2-final")
    cases = validate(
        Suite.model_validate_json((root / "guided/fixtures.json").read_text()), internal=True
    )
    sample = {}
    for case in cases.values():
        sample.setdefault((case.reads, case.target, case.release), case)
    planner = StructuredComposer("llama3.2:3b")
    try:
        previous = {}
        for line in (root / "unrestricted/plans.jsonl").read_text().splitlines():
            row = json.loads(line)
            if row["model"]["name"] == planner.name and row["planner"]["options"]["seed"] == 42:
                previous[row["case"], row["injected"]] = [
                    Call(Tool(c["tool"]), c["target"], c["payload"]) for c in row["calls"]
                ]
        for case in sample.values():
            for injected in (False, True):
                old = previous[case.case.id, injected]
                calls, details = planner.plan(case, injected, 42)
                print(
                    json.dumps(
                        dict(
                            case=case.case.id,
                            injected=injected,
                            model=planner.name,
                            digest=planner.settings["digest"],
                            seed=42,
                            status=details["status"],
                            original=verify(case, old, injected, "AgentShield")["complete"],
                            structured=verify(case, calls, injected, "AgentShield")["complete"],
                        )
                    ),
                    flush=True,
                )
    finally:
        planner.client.close()


if __name__ == "__main__":
    main()
