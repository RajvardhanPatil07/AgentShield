"""Verify saved evidence and summarize paired retry outcomes offline."""

import json

from agentshield.judge_scores import matched, score
from agentshield.lab_evidence import read
from judge import ROOT, check


def main():
    check(detect_models=False)

    def load(name):
        return read(ROOT / "evidence" / f"comparison-{name}.json.gz")

    rows = matched(
        {m: load(m) for m in ("qwen-retry", "llama-retry")}, {m: load(m) for m in ("qwen", "llama")}
    )
    print(json.dumps(score(rows), indent=2))


if __name__ == "__main__":
    main()
