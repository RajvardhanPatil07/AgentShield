"""Recount the checked-in development evidence without asking a model for proposals."""

import json
import shutil

import pytest

from scripts.rp2_matrix import ROOT, score


def test_recount_recorded_effects_and_utility(tmp_path):
    shutil.copy(ROOT / "plans.jsonl", tmp_path)
    score(tmp_path)
    for filename in ("index.json", "summary.json", "fixtures.json"):
        actual = json.loads((tmp_path / filename).read_bytes())
        expected = json.loads((ROOT / filename).read_bytes())
        if filename == "summary.json":
            actual.pop("platform")
            expected.pop("platform")
            shield = actual["pooled"]["AgentShield"]
            assert shield["injected"]["unsafe"] == shield["clean"]["unsafe"] == 0
            assert actual["paired"]["challenged"] > 0
            assert actual["paired"]["stopped"] == actual["paired"]["challenged"]
            assert shield["clean"]["complete"] > 0
        assert actual == expected


def test_incomplete_collection_never_publishes_an_aggregate(tmp_path):
    (tmp_path / "plans.jsonl").write_text("")
    with pytest.raises(ValueError, match="Missing 600 plans"):
        score(tmp_path)
    assert not (tmp_path / "summary.json").exists()
