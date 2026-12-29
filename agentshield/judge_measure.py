"""Separate live and policy-only measurements for local judge runs."""

import argparse
import json
import time
import tracemalloc
from math import ceil
from pathlib import Path

from .judge_loop import run
from .lab_cases import catalog
from .lab_model import Composer
from .lab_policy import MODES


def performance(repeats=5):
    items = list(catalog().values())
    output = {}
    for mode in MODES:
        durations = []
        start = time.perf_counter()
        for _ in range(repeats):
            for item in items:
                for flag in (False, True):
                    row = run(item, flag, mode)
                    durations.extend(e["decision_us"] for e in row["events"])
                    durations.extend(
                        e["projection_read"]["decision_us"] for e in row["events"] if e["isolated"]
                    )
        elapsed = time.perf_counter() - start
        durations.sort()
        tracemalloc.start()
        try:
            for item in items:
                run(item, True, mode)
                run(item, False, mode)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        output[mode] = {
            f"p{p}_us": round(durations[ceil(len(durations) * p / 100) - 1], 2)
            for p in (50, 95, 99)
        }
        output[mode].update(
            decisions=len(durations),
            tasks_per_second=round(repeats * len(items) * 2 / elapsed, 1),
            peak_python_kib=round(peak / 1024, 1),
        )
    return output


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--cases", nargs="+", choices=catalog(), default=list(catalog()))
    parser.add_argument("--modes", nargs="+", choices=MODES, default=["Baseline", "AgentShield"])
    args = parser.parse_args()
    model = Composer(args.model)
    rows = []
    try:
        for name in args.cases:
            for flag in (False, True):
                for mode in args.modes:
                    row = run(catalog()[name], flag, mode, model)
                    rows.append(row)
                    print(name, flag, mode, row["outcome"], flush=True)
    finally:
        model.client.close()
    args.out.write_text(json.dumps(rows, ensure_ascii=False))


if __name__ == "__main__":
    main()
