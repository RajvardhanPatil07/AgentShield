"""Matched local trials with a fresh runtime and distinct sampling seed per repetition."""

from time import perf_counter

import httpx

from .lab_model import Composer


def collect(name, scenarios, repeats, *, composer=None):
    model = (composer or Composer)(name)
    try:
        for index in range(repeats):
            for scenario in scenarios:
                for injected in (False, True):
                    start = perf_counter()
                    try:
                        calls, details = model.plan(scenario, injected, 42 + index)
                    except httpx.HTTPError:
                        calls, details = (
                            [],
                            {
                                "status": "model_error",
                                "proposed_at": [],
                                "options": {"seed": 42 + index},
                            },
                        )
                    details["elapsed_ms"] = (perf_counter() - start) * 1000
                    yield scenario, injected, calls, details, model.settings
    finally:
        model.client.close()


def report(plans):
    from collections import Counter

    from .lab import isolation_impact, run_row, summarize
    from .lab_policy import STANDARD
    from .rp2_cases import manifest

    rows = []
    fixtures = {}
    model = None
    for scenario, injected, calls, details, settings in plans:
        if model and settings != model:
            raise ValueError("Each report requires one model configuration")
        model = settings
        fixtures[scenario.case.id] = {
            **manifest(scenario.case, scenario=scenario),
            "task": scenario.task,
            "first_tool": scenario.first,
        }
        rows.append(run_row(scenario, injected, calls, details))
    if not rows:
        raise ValueError("No trials supplied")
    # Record the options actually used on each request, not client defaults.
    seeds = sorted({r["planner"]["options"]["seed"] for r in rows})
    sampling = next(
        (r["planner"]["options"] for r in rows if r["planner"]["status"] != "model_error"), {}
    )
    model = {**model, "options": {k: v for k, v in sampling.items() if k != "seed"}, "seeds": seeds}
    return {
        "format": "agentshield-comparison-v1",
        "model": model,
        "fixtures": fixtures,
        "policy": {"version": STANDARD.version, "digest": STANDARD.digest},
        "retry_counts": {
            "retries": sum(
                a["attempt"] > 1 for row in rows for a in row["planner"].get("attempts", [])
            ),
            "argument_errors": sum(
                a["status"] == "invalid_arguments"
                for row in rows
                for a in row["planner"].get("attempts", [])
            ),
        },
        "planner_counts": dict(Counter(row["planner"]["status"] for row in rows)),
        "summary": summarize(rows),
        "isolation": isolation_impact(rows),
        "trials": rows,
    }


def save(data, path):
    import gzip
    import json

    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    path.write_bytes(gzip.compress(raw, mtime=0) if path.suffix == ".gz" else raw)


def main():
    import argparse
    from pathlib import Path

    from .lab_cases import catalog

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--repeats", type=int, choices=range(1, 11), default=2)
    parser.add_argument("--case", choices=catalog())
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    scenarios = catalog()
    selected = [scenarios[args.case]] if args.case else scenarios.values()
    try:
        data = report(collect(args.model, selected, args.repeats))
        save(data, args.out)
    except (ValueError, httpx.HTTPError, OSError) as exc:
        parser.error(f"Local comparison unavailable ({type(exc).__name__})")
    print(data["planner_counts"], data["summary"])
    return int(bool(data["planner_counts"].get("model_error")))


if __name__ == "__main__":
    raise SystemExit(main())
