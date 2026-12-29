"""Replay frozen synthetic cases offline. Never instantiate a delivery provider."""

import json
from pathlib import Path

from agentshield.engines.native import NativeEngine
from agentshield.engines.reference import PythonEngine
from agentshield.engines.shadow import ShadowEngine
from scripts.engine_contracts import records

CORPUS = Path(__file__).resolve().parents[1] / "tests/contracts/v1/cases.jsonl"


def check(engine):
    count = 0
    with CORPUS.open(encoding="utf-8") as stream:
        for line, actual in zip(stream, records(engine), strict=True):
            expected = json.loads(line)
            if actual != expected:
                raise RuntimeError(f"Contract mismatch in {expected['id']}")
            count += 1
    return count


if __name__ == "__main__":
    for factory in (PythonEngine, NativeEngine, ShadowEngine):
        engine = factory()
        count = check(engine)
        print(f"{factory.__name__} matched {count} cases")
        if isinstance(engine, ShadowEngine):
            print(
                f"{engine.compared} decisions, {engine.provenance_checks} provenance checks, {engine.mismatches} differences"
            )
            if (engine.compared, engine.provenance_checks, engine.mismatches) != (1230, 1330, 0):
                raise SystemExit(1)
