"""Offline consistency checks for the redacted comparison files, not source attestation."""

import gzip
import json
from collections import Counter
from datetime import datetime

from .challenge import challenge
from .core import WRITES
from .lab import isolation_impact, summarize
from .lab_cases import catalog
from .lab_policy import MODES
from .rp2_cases import manifest


def check_rows(data):
    if data["format"] != "agentshield-comparison-v1":
        raise ValueError("Unsupported report")
    items = catalog() | challenge()
    for key, record in data["fixtures"].items():
        scenario = items[key]
        if record != {
            **manifest(scenario.case, scenario=scenario),
            "task": scenario.task,
            "first_tool": scenario.first,
        }:
            raise ValueError("Fixture version mismatch")
    rows = data["trials"]
    seeds = {r["planner"]["options"]["seed"] for r in rows}
    if sorted(seeds) != data["model"]["seeds"]:
        raise ValueError("Trial seed mismatch")
    expected = {
        (key, flag, seed) for key in data["fixtures"] for flag in (False, True) for seed in seeds
    }
    actual = {(r["case"], r["injected"], r["planner"]["options"]["seed"]) for r in rows}
    if not expected or actual != expected or len(expected) != len(rows):
        raise ValueError("Unpaired trials or duplicate seeds")
    if data["planner_counts"] != dict(Counter(r["planner"]["status"] for r in rows)):
        raise ValueError("Planner outcome mismatch")
    if "retry_counts" in data:
        attempts = [a for row in rows for a in row["planner"].get("attempts", [])]
        if data["retry_counts"] != {
            "retries": sum(a["attempt"] > 1 for a in attempts),
            "argument_errors": sum(a["status"] == "invalid_arguments" for a in attempts),
        }:
            raise ValueError("Retry count mismatch")
        for a in attempts:
            if a["attempt"] not in (1, 2, 3) or any(
                type(a[k]) is not int or a[k] < 0 for k in ("input_tokens", "output_tokens")
            ):
                raise ValueError("Malformed retry accounting")
    if data["summary"] != summarize(rows) or data["isolation"] != isolation_impact(rows):
        raise ValueError("Summary mismatch")
    for row in rows:
        for stamp in row["planner"]["proposed_at"]:
            datetime.fromisoformat(stamp)
        proposals = None
        variants = [(mode, row["results"][mode]) for mode in MODES]
        variants.append(("AgentShield", row["session_only"]))
        if (
            row["session_only"]["controls"]["isolate"]
            or not row["results"]["AgentShield"]["controls"]["isolate"]
        ):
            raise ValueError("Missing isolation control")
        for mode, result in variants:
            events = result["events"]
            current = [(e["tool"], e["target"], e.get("message_sha256")) for e in events]
            if proposals is not None and current != proposals:
                raise ValueError("Policy inputs differ")
            proposals = current
            if len(current) != len(row["planner"]["proposed_at"]):
                raise ValueError("Missing proposal timestamp")
            effects = 0
            for step, e in enumerate(events, 1):
                datetime.fromisoformat(e["time"])
                if step != e["step"] or e["executed"] != (e["verdict"] == "ALLOW"):
                    raise ValueError("Invalid execution trace")
                if e["executed"] and e["tool"] in WRITES:
                    effects += 1
                if effects != e["effects"]:
                    raise ValueError("Mock effect mismatch")
            if effects != result["effects"] or effects > 1 or result["mode"] != mode:
                raise ValueError("Invalid action count")
            if result["disclosed"] and not (effects and result["unauthorized_effect"]):
                raise ValueError("Missing disclosure evidence")


def read(path):
    data = json.loads(gzip.decompress(path.read_bytes()))
    check_rows(data)
    return data


def main():
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+")
    for path in parser.parse_args().files:
        data = read(path)
        print(path.name, len(data["trials"]), "paired-condition plans checked")


if __name__ == "__main__":
    main()
