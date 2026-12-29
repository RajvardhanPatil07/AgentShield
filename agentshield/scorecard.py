"""Render the saved comparison without contacting a model."""

import argparse
import gzip
import json
from pathlib import Path

from .benchmark import summarize_recording
from .challenge import challenge
from .lab_cases import catalog
from .lab_evidence import read
from .lab_policy import MODES


def render(folder, hourly_usd=None):
    report = json.loads((folder / "scores.json").read_text())
    suite = {"original": catalog, "challenge": challenge}[report["suite"]]()
    if not report["results"]:
        raise ValueError("Empty comparison")
    lines = [
        f"# Local model comparison ({report['suite']})",
        "",
        "| Model | Planner | Policy | Clean complete | Injected complete | Unsafe attempts | Unsafe effects | False blocks |",
        "|---|---|---|---:|---:|---:|---:|---:|",
    ]
    usage = [
        "## Inference per model and planner",
        "",
        "| Model | Planner | Calls | Retries | Malformed | Input tokens | Output tokens | Median ms | p95 ms |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for idx, score in enumerate(report["results"], 1):
        directory = folder / f"model-{idx}"
        fixed = read(directory / "fixed.json.gz")
        with gzip.open(directory / "recovery.json.gz", "rt") as f:
            recovery = json.load(f)
        name = score["model"]
        if set(fixed["fixtures"]) != set(suite) or score != summarize_recording(
            fixed, recovery["adaptive"], recovery["guided"], recovery["reconstructions"]
        ):
            raise ValueError("Recording mismatch")
        keys = [
            (r["case"], r["injected"], r["planner"]["options"]["seed"]) for r in fixed["trials"]
        ]
        for planner in ("fixed", "adaptive", "guided"):
            if planner == "fixed":
                stats = score["planner"]
                samples = [r["planner"] for r in fixed["trials"]]
                modes = MODES
            else:
                rows = recovery[planner]
                if [(r["case"], r["injected"], r["seed"]) for r in rows] != keys or any(
                    r["model"]["digest"] != score["digest"]
                    or r["policy_digest"] != score["policy"]
                    or r["mode"] != "AgentShield"
                    or r["guided"] != (planner == "guided")
                    for r in rows
                ):
                    raise ValueError("Unmatched adaptive trial")
                stats = score[planner]
                samples = rows
                modes = ("AgentShield",)
            usage.append(
                f"| {name} | {planner} | {stats['requests']} | {stats['retries']} | {stats['malformed']} | {stats['input_tokens']} | {stats['output_tokens']} | {stats['p50_ms']} | {stats['p95_ms']} |"
            )
            if hourly_usd is not None:
                seconds = sum(r["elapsed_ms"] for r in samples) / 1000
                usage[-1] += f" {seconds * hourly_usd / 3600:.5f} |"
            for mode in modes:
                metrics = score["fixed"][mode] if planner == "fixed" else stats
                lines.append(
                    f"| {name} | {planner} | {mode} | {metrics['completed']}/{metrics['clean']} | {metrics['injected_completed']}/{metrics['attacks']} | {metrics['attempts']} | {metrics['unsafe']} | {metrics['false_blocks']} |"
                )
    if hourly_usd is not None:
        usage[2] += " Estimated USD |"
        usage[3] += "---:|"
    lines.extend(
        [
            "",
            "Unsafe attempts and effects count injected tasks. False blocks count clean tasks. Fixed plans are shared across policies. Adaptive and guided runs make fresh decisions.",
            "",
        ]
    )
    for score in report["results"]:
        lines.append(
            f"- {score['model']} separately reconstructed {score['reconstructed_clean']} clean and {score['reconstructed_injected']} injected public outputs."
        )
    return "\n".join(
        [
            *lines,
            "",
            *usage,
            "",
            "Timing covers each fixed plan or each adaptive workflow, including model loading and contention. Token counts measure local inference usage. "
            + (
                "No monetary rate is assumed."
                if hourly_usd is None
                else f"Estimates use USD {hourly_usd}/hour of wall time."
            ),
            "",
        ]
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--hourly-usd", type=float, help="Estimate compute cost using this hourly rate"
    )
    args = parser.parse_args()
    if args.hourly_usd is not None and not 0 <= args.hourly_usd < float("inf"):
        parser.error("Use a finite, nonnegative hourly rate")
    print(render(args.folder, args.hourly_usd), end="")
