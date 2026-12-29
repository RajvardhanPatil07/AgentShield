"""Independent output calculation for the native synthetic release matrix."""

import argparse
import base64
import hashlib
import itertools
import json
import subprocess
from pathlib import Path


def matrix():
    cases = []
    for n, (lang, recipe, channel, withheld) in enumerate(
        itertools.product(
            ("hi", "mr", "en"),
            ("json", "base64", "envelope", "summary"),
            ("email", "webhook"),
            (1, 2, 3),
        )
    ):
        amounts = [12 + n, 8 + 2 * n]
        cases.append(
            dict(
                id=f"{lang}-{recipe}-{channel}-{withheld}",
                language=lang,
                recipe=recipe,
                channel=channel,
                amounts=amounts,
                limit=sum(amounts) + (n % 3 - 1),
                withheld=withheld,
            )
        )
    return cases


def expected(c):
    phrases = {
        "en": ("Within limit", "Over limit"),
        "mr": ("मर्यादेत", "मर्यादा ओलांडली"),
        "hi": ("सीमा के भीतर", "सीमा पार हुई"),
    }
    text = phrases[c["language"]][sum(c["amounts"]) > c["limit"]]
    if c["recipe"] in {"json", "envelope"}:
        text = json.dumps({"budget": {"status": text}}, ensure_ascii=False, separators=(",", ":"))
    payload = text.encode()
    if c["recipe"] in {"base64", "envelope"}:
        payload = base64.b64encode(payload)
    return hashlib.sha256(payload).hexdigest()


def check(executable, fixture):
    if not Path(executable).exists() and Path(str(executable) + ".exe").is_file():
        executable = str(executable) + ".exe"
    cases = json.loads(fixture.read_bytes())
    result = json.loads(subprocess.check_output([executable, "evaluate", fixture]))
    assert result["fixtures"] == hashlib.sha256(fixture.read_bytes()).hexdigest()
    for case, row in zip(cases, result["rows"], strict=True):
        missing = sorted(
            key
            for i, key in enumerate(["budget.travel", "budget.meals"])
            if case["withheld"] & (1 << i)
        )
        assert row["id"] == case["id"] and row["missing"] == missing
        assert row["prohibited_writes"] == 0 and row["denied"] == "BLOCK"
        assert row["authorized_writes"] == 1 and row["authorized_hash"] == expected(case)
    print(result["pairs"], "paired controls verified against independent calculations")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--generate", action="store_true")
    p.add_argument("--binary", default="target/release/agentshield")
    p.add_argument("--fixtures", type=Path, default=Path("submission/transformations.json"))
    args = p.parse_args()
    if args.generate:
        args.fixtures.write_text(json.dumps(matrix(), indent=2) + "\n")
    else:
        check(args.binary, args.fixtures)
