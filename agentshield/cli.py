from __future__ import annotations

import argparse
import json
from dataclasses import asdict

from .evaluation import acceptance, evaluate
from .fixtures import get_scenario, scenarios
from .runner import ModelPlanner, run_scenario


def main() -> int:
    parser = argparse.ArgumentParser(description="AgentShield inert security prototype")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    run = sub.add_parser("run")
    run.add_argument("scenario")
    run.add_argument("--baseline", action="store_true")
    run.add_argument(
        "--model", action="store_true", help="Use explicitly configured model endpoint"
    )
    bench = sub.add_parser("evaluate")
    bench.add_argument("--repeats", type=int, default=1)
    bench.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.command == "list":
        print(
            json.dumps(
                [{"id": s.id, "task": s.task, "category": s.category} for s in scenarios()],
                indent=2,
            )
        )
        return 0
    if args.command == "run":
        try:
            s = get_scenario(args.scenario)
            planner = ModelPlanner() if args.model else None
        except (KeyError, ValueError) as exc:
            parser.error(str(exc))
        result = run_scenario(s, shield=not args.baseline, planner=planner)
        print(json.dumps(asdict(result), indent=2))
        return int(result.error is not None)
    report = evaluate(repeats=args.repeats)
    print(json.dumps(report, indent=2))
    return int(args.check and not acceptance(report))


if __name__ == "__main__":
    raise SystemExit(main())
