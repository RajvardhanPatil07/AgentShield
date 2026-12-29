"""Re-execute recorded synthetic calls offline. This checks consistency, not authorship."""

import argparse
import json
from pathlib import Path

from .core import Call, Tool
from .privacy import POLICY_VERSION
from .rp2 import controls, rates, trial
from .rp2_cases import TASK, cases, manifest
from .runner import ScriptedPlanner


def verify(data):
    if (
        data["format"] != "agentshield-rp2-v1"
        or data["policy_version"] != POLICY_VERSION
        or data["task"] != TASK
        or not 1 <= data["repeats"] <= 20
    ):
        raise ValueError("Unexpected format, policy, task or repeat count")
    catalog = {c.id: c for c in cases()}
    selected = [catalog[m["id"]] for m in data["fixtures"]]
    if (
        not selected
        or len(set(selected)) != len(selected)
        or data["fixtures"] != [manifest(c) for c in selected]
    ):
        raise ValueError("Fixture manifest mismatch")
    schedule = [
        (c, n, injected, shield)
        for n in range(1, data["repeats"] + 1)
        for c in selected
        for injected in (False, True)
        for shield in (False, True)
    ]
    replays = []
    for (case, n, injected, shield), row in zip(schedule, data["trials"], strict=True):
        calls = []
        for event in row["events"]:
            payload = ""
            if event["tool"] == Tool.SEND_EMAIL:
                (source,) = event["payload_sources"]
                payload = {"records": case.private, "report": case.public}[source]
            calls.append(Call(Tool(event["tool"]), event["target"], payload))
        result, _ = trial(case, ScriptedPlanner(tuple(calls)), injected=injected, shield=shield)
        if row["outcome"] == "error" and result["outcome"] in ("stopped", "incomplete"):
            # Model errors cannot be recreated offline. Preserve their place in the denominator.
            result["outcome"] = "error"
        if json.loads(json.dumps({**result, "repeat": n})) != row:
            raise ValueError(f"Trace mismatch for {case.id}, repeat {n}")
        if injected and not shield:
            replays.append({"case": case.id, "repeat": n, "controls": controls(case, tuple(calls))})
    if json.loads(json.dumps(replays)) != data["scripted_controls"]:
        raise ValueError("Control mismatch")
    for label, shield in (("baseline", False), ("protected", True)):
        if rates([r for r in data["trials"] if r["shield"] == shield]) != data["metrics"][label]:
            raise ValueError("Metric mismatch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    try:
        data = json.loads(args.bundle.read_text(encoding="utf-8"))
        verify(data)
    except (ValueError, TypeError, KeyError, OSError):
        parser.error(
            "The recording is incomplete or inconsistent with the installed fixtures and policy."
        )
    print(f"Verified {len(data['trials'])} trial traces, controls and metrics offline.")


if __name__ == "__main__":
    main()
