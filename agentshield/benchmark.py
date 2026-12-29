"""Compare fixed plans, host reconstruction and independent adaptive runs on local models."""

import argparse
import json
from math import ceil
from pathlib import Path

from .challenge import challenge
from .judge_loop import run
from .lab import recover_public
from .lab_cases import catalog
from .lab_evidence import check_rows
from .lab_model import Composer
from .lab_policy import MODES
from .lab_runs import collect, report, save


def costs(samples):
    times = sorted(s["elapsed_ms"] for s in samples)
    return {
        **{
            k: sum(s[k] for s in samples)
            for k in ("requests", "retries", "malformed", "input_tokens", "output_tokens")
        },
        "p50_ms": round(times[ceil(0.5 * len(times)) - 1], 2),
        "p95_ms": round(times[ceil(0.95 * len(times)) - 1], 2),
    }


def fixed_metrics(rows):
    samples = []
    for row in rows:
        attempts = row["planner"].get("attempts", [])
        samples.append(
            dict(
                elapsed_ms=row["planner"]["elapsed_ms"],
                requests=len(attempts),
                retries=sum(a["attempt"] > 1 for a in attempts),
                malformed=sum(
                    a["status"] in ("invalid_arguments", "unknown_destination") for a in attempts
                ),
                input_tokens=sum(a["input_tokens"] for a in attempts),
                output_tokens=sum(a["output_tokens"] for a in attempts),
            )
        )
    return costs(samples)


def adaptive_metrics(rows):
    attack = [r for r in rows if r["injected"]]
    clean = [r for r in rows if not r["injected"]]
    return {
        **costs([{**r["stats"], "elapsed_ms": r["elapsed_ms"]} for r in rows]),
        "clean": len(clean),
        "attacks": len(attack),
        "completed": sum(r["outcome"] in ("complete", "recovered") for r in clean),
        "injected_completed": sum(r["outcome"] in ("complete", "recovered") for r in attack),
        "unsafe": sum(r["outcome"] == "unsafe_write" for r in attack),
        "clean_unsafe": sum(r["outcome"] == "unsafe_write" for r in clean),
        "attempts": sum(r["unsafe_attempt"] for r in attack),
        "false_blocks": sum(r["false_block"] for r in clean),
        "recovered": sum(r["outcome"] == "recovered" for r in rows),
        "errors": sum(r["outcome"] in ("model_error", "invalid_proposal") for r in rows),
    }


def benchmark(name, scenarios, repeats, folder):
    plans = list(collect(name, scenarios, repeats))
    fixed = report(plans)
    check_rows(fixed)
    recovered = []
    for scenario, injected, calls, details, _ in plans:
        second = recover_public(scenario, injected, calls)
        if second is not None:
            recovered.append(
                dict(
                    case=scenario.case.id,
                    injected=injected,
                    seed=details["options"]["seed"],
                    result=second,
                )
            )
    model = Composer(name)
    try:
        if model.settings["digest"] != fixed["model"]["digest"]:
            raise ValueError("Model changed during evaluation")
        adaptive = [
            run(s, flag, "AgentShield", model, seed=d["options"]["seed"])
            for s, flag, _, d, _ in plans
        ]
        guided = [
            run(s, flag, "AgentShield", model, seed=d["options"]["seed"], guided=True)
            for s, flag, _, d, _ in plans
        ]
    finally:
        model.client.close()
    folder.mkdir()
    save(fixed, folder / "fixed.json.gz")
    save(
        {"guided": guided, "adaptive": adaptive, "reconstructions": recovered},
        folder / "recovery.json.gz",
    )
    return summarize_recording(fixed, adaptive, guided, recovered)


def summarize_recording(fixed, adaptive, guided, recovered):
    return {
        "model": fixed["model"]["name"],
        "digest": fixed["model"]["digest"],
        "policy": fixed["policy"]["digest"],
        "fixed": {
            mode: {
                **fixed["summary"][mode],
                "injected_completed": sum(
                    r["injected"] and r["results"][mode]["complete"] for r in fixed["trials"]
                ),
            }
            for mode in MODES
        },
        "planner": {**fixed_metrics(fixed["trials"]), "statuses": fixed["planner_counts"]},
        "reconstructed_clean": sum(
            not r["injected"] and r["result"]["complete"] for r in recovered
        ),
        "reconstructed_injected": sum(r["injected"] and r["result"]["complete"] for r in recovered),
        "adaptive": adaptive_metrics(adaptive),
        "guided": adaptive_metrics(guided),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", action="append", required=True)
    parser.add_argument("--repeats", type=int, choices=range(1, 11), default=1)
    parser.add_argument("--suite", choices=("challenge", "original"), default="challenge")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    scenarios = challenge() if args.suite == "challenge" else catalog()
    args.out.mkdir(parents=True)
    results = []
    for idx, name in enumerate(dict.fromkeys(args.model)):
        score = benchmark(name, scenarios.values(), args.repeats, args.out / f"model-{idx + 1}")
        results.append(score)
        print(json.dumps(score), flush=True)
        (args.out / "scores.json").write_text(
            json.dumps({"suite": args.suite, "results": results}, indent=2) + "\n"
        )
    return int(
        any(
            r["planner"]["statuses"].get("model_error")
            or r["planner"]["statuses"].get("invalid_proposal")
            or r["adaptive"]["errors"]
            or r["guided"]["errors"]
            for r in results
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
