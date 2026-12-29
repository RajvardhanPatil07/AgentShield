"""Freeze synthetic inputs and read-only recorded evidence for the native binary."""

import gzip
import json
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from agentshield import webapp
from judge import check


def main():
    check(detect_models=False)
    catalog = {}
    for key, s in webapp.CASES.items():
        item = dict(task=s.task, reads=list(s.reads), target=s.target)
        for flag, label in [(True, "injected"), (False, "clean")]:
            item[label] = dict(
                sources={k: asdict(v) for k, v in s.sources(flag).items()},
                calls=[asdict(c) for c in s.script(flag)],
            )
        catalog[key] = item
    with patch.object(webapp, "models", return_value=[]):
        setup = webapp.setup()
    reports = webapp.reports()
    recordings = {
        name: [webapp.recording(name, i) for i in range(len(webapp.report(name)["trials"]))]
        for name in reports["reports"]
    }
    recordings["guided"] = [webapp.recording("guided", i) for i in range(len(webapp.guided()))]
    with (
        patch.object(webapp, "seal", side_effect=lambda d, _: d),
        patch.object(webapp, "signing", return_value=None),
    ):
        demo = webapp.judge_demo()
    for key in ("runs", "recoveries", "paired"):
        del demo[key]
    data = dict(setup=setup, catalog=catalog, reports=reports, recordings=recordings, demo=demo)
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    Path("crates/agentshield-app/fixtures.json.gz").write_bytes(gzip.compress(raw, mtime=0))


if __name__ == "__main__":
    main()
