"""Check frozen inputs and reproduce every holdout result in an offline scratch directory."""

import argparse
import gzip
import hashlib
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from agentshield.lab_policy import STANDARD
from scripts.rp2_holdout import Suite, validate
from scripts.rp2_matrix import POLICIES, score


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def strip_timing(event):
    return {
        k: strip_timing(v) if isinstance(v, dict) else v
        for k, v in event.items()
        if k not in ("decision_us", "time")
    }


def confirm(folder):
    meta = json.loads((folder / "freeze.json").read_bytes())
    raw = folder / "fixtures.json"
    require(sha(raw) == meta["sha256"], "Fixture digest mismatch")
    require(meta["policy"] == STANDARD.digest, "Policy changed")
    root = Path(__file__).resolve().parents[1]
    for filename, digest in meta["code_sha256"].items():
        path = Path(filename)
        require(
            path.parent.name in {"agentshield", "scripts"} and path.suffix == ".py",
            "Invalid source path",
        )
        local = root / path.parent.name / path.name
        require(sha(local) == digest, f"Code changed in {local.name}")
    cases = validate(Suite.model_validate_json(raw.read_bytes()), internal=meta["internal"])
    require(len(cases) == meta["pairs"] == 120, "Invalid pair count")
    with TemporaryDirectory() as work:
        tmp = Path(work)
        shutil.copyfile(folder / "plans.jsonl", tmp / "plans.jsonl")
        score(tmp, cases=cases, external=meta)
        for name in ["summary.json", "index.json"]:
            before, after = (json.loads((p / name).read_bytes()) for p in [folder, tmp])
            if name == "summary.json":
                before.pop("platform")
                after.pop("platform")
            require(before == after, f"{name} mismatch")
        count = 0
        with (
            gzip.open(folder / "traces.jsonl.gz") as saved,
            gzip.open(tmp / "traces.jsonl.gz") as repeated,
        ):
            for a, b in zip(saved, repeated, strict=True):
                old, new = json.loads(a), json.loads(b)
                for mode in POLICIES:
                    for result in (old, new):
                        result[mode]["events"] = [strip_timing(e) for e in result[mode]["events"]]
                require(old == new, f"Trace mismatch at row {count + 1}")
                count += 1
        require(count == 1440, "Incomplete traces")
    return {
        "plans_verified": count,
        "replays_verified": count * len(POLICIES),
        "plans_sha256": sha(folder / "plans.jsonl"),
        "internal": meta["internal"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(confirm(parser.parse_args().folder), indent=2))
