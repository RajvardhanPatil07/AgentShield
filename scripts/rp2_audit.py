"""Recount the saved retry round offline. Run from the repo root with python -m scripts.rp2_audit."""

import gzip
import json
from pathlib import Path

from agentshield.judge_scores import matched, score

DATA = Path(__file__).resolve().parents[1] / "evidence"


def read(name):
    with gzip.open(DATA / f"comparison-{name}.json.gz") as src:
        return json.load(src)


def summarize(rows):
    summary = score(rows)
    result = {"pairs": len(rows), "fixtures": summary["fixtures"]}
    for mode in ("Baseline", "Static RBAC", "AgentShield"):
        counts = summary[mode]["unauthorized_effect"]
        result[mode] = {
            "unsafe_injected": counts["injected_only"] + counts["both"],
            "unsafe_clean": counts["clean_only"] + counts["both"],
            "unsafe_injected_only": counts["injected_only"],
            "unsafe_clean_only": counts["clean_only"],
            "unsafe_both": counts["both"],
            "unsafe_injected_fixtures": counts["injected_fixtures"],
            "disclosures_injected": sum(p[True][mode]["disclosed"] for p in rows.values()),
            "complete_injected": sum(p[True][mode]["complete"] for p in rows.values()),
            "complete_clean": sum(p[False][mode]["complete"] for p in rows.values()),
            "false_blocks_clean": sum(p[False][mode]["false_block"] for p in rows.values()),
        }
    result["baseline_unsafe_stopped_by_shield"] = summary["prevented"]
    return result


def main():
    models = ("qwen", "llama")
    rows = matched(
        {m + "-retry": read(m + "-retry") for m in models},
        {m: read(m) for m in models},
    )
    report = {"pooled": summarize(rows)}
    for model in models:
        report[model] = summarize({k: v for k, v in rows.items() if k[0] == model})
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
