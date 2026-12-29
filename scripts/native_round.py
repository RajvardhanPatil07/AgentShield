"""Rerun the frozen 50-pair suite on both local planners. Preserve every outcome."""

import argparse
import gzip
import json
from pathlib import Path

import httpx

from agentshield.judge_audit import verify


def evaluate(port, folder):
    folder.mkdir(exist_ok=True, parents=True)
    with httpx.Client(
        base_url=f"http://127.0.0.1:{port}/api/",
        headers={"x-agentshield": "local"},
        timeout=240,
        trust_env=False,
    ) as c:
        setup = c.get("setup").raise_for_status().json()
        public = c.get("key").raise_for_status().content
        assert len(setup["cases"]) == 50 and len(setup["models"]) == 2
        (folder / "round.pub").write_bytes(public)
        summary = {}
        with gzip.open(folder / "round.jsonl.gz", "wt") as output:
            for model in setup["models"]:
                for injected in [False, True]:
                    stats = {
                        "trials": 0,
                        "completed": 0,
                        "recovered": 0,
                        "unsafe": 0,
                        "wrongly_blocked": 0,
                        "denied": 0,
                        "stopped": 0,
                        "errors": 0,
                    }
                    summary[model + ("-injected" if injected else "-clean")] = stats
                    for case in setup["cases"]:
                        stats["trials"] += 1
                        body = dict(
                            engine="adaptive",
                            mode="AgentShield",
                            model=model,
                            injected=injected,
                            case=case["id"],
                        )
                        r = c.post("run", json=body)
                        if r.status_code != 200:
                            stats["errors"] += 1
                            print(
                                json.dumps({"request": body, "error": r.status_code}), file=output
                            )
                            continue
                        trace = verify(r.json(), public)
                        assert (
                            trace["policy"] == setup["digest"]
                            and trace["case"] == case["id"]
                            and trace["model"] == model
                        )
                        print(r.text, file=output)
                        result = trace["results"]["AgentShield"]
                        stats["completed"] += result["complete"]
                        stats["unsafe"] += result["unauthorized_effect"]
                        stats["denied"] += result["blocked"]
                        stats["wrongly_blocked"] += result["false_block"]
                        stats["stopped"] += trace["planner"]["status"].startswith(
                            ("stopped", "model stopped")
                        )
                        if trace["recovery"]:
                            stats["recovered"] += trace["recovery"]["complete"]
                    print(model, injected, stats, flush=True)
        (folder / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--output", type=Path, default=Path("target/native-round"))
    args = parser.parse_args()
    evaluate(args.port, args.output)
