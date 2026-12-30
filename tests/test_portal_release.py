import hashlib
import json
import subprocess

import pytest

from deploy.portal.installers import native_links
from deploy.portal.pages import PAGES, benchmarks, external_benchmark, source_revision
from deploy.portal.presentation import release_source_label
from deploy.portal.staging import LIVE, prepare


def test_published_totals_are_reproducible(tmp_path):
    benchmarks(tmp_path)
    groups = json.loads((tmp_path / "models.json").read_text())
    assert len(groups) == 6
    for policy, expected in {
        "AgentShield": [200, 0, 180, 3],
        "Static RBAC": [200, 17, 183, 0],
        "Baseline": [200, 20, 183, 0],
    }.items():
        assert [sum(group[policy][i] for group in groups.values()) for i in range(4)] == expected


def test_installer_review_and_digest_required(tmp_path, monkeypatch):
    monkeypatch.delenv("REVIEWED_INSTALLERS", raising=False)
    assert native_links(tmp_path) == ""
    manifest = tmp_path / "reviewed.json"
    monkeypatch.setenv("REVIEWED_INSTALLERS", str(manifest))
    artifact = tmp_path / "AgentShield-Lab-test.pkg"
    artifact.write_bytes(b"fixture")
    entry = {"filename": artifact.name, "sha256": hashlib.sha256(artifact.read_bytes()).hexdigest()}

    def write():
        manifest.write_text(json.dumps({"mac-arm64": entry}))

    write()
    with pytest.raises(ValueError, match="approval"):
        native_links(tmp_path)
    entry["signature_verified"] = True
    write()
    assert artifact.name in native_links(tmp_path)
    artifact.write_bytes(b"modified")
    with pytest.raises(ValueError, match="changed"):
        native_links(tmp_path)
    entry["filename"] = "AgentShield-Lab-unsigned.pkg"
    write()
    with pytest.raises(ValueError, match="approval"):
        native_links(tmp_path)


def test_staging_refuses_live_origin(monkeypatch):
    monkeypatch.setenv("STAGING_ORIGIN", LIVE)
    monkeypatch.setenv("STAGING_PROJECT_REF", "a" * 20)
    monkeypatch.setenv("STAGING_PUBLISHABLE_KEY", "sb_publishable_test")
    with pytest.raises(ValueError, match="staging origin"):
        prepare()


@pytest.mark.parametrize("changes", ["", " M agentshield/site/app.js\n"])
def test_release_source_revision_matches_checkout(monkeypatch, changes):
    commit = "a" * 40

    def run(command, **kwargs):
        output = commit + "\n" if command[1] == "rev-parse" else changes
        return subprocess.CompletedProcess(command, 0, stdout=output)

    monkeypatch.setattr("deploy.portal.pages.subprocess.run", run)
    revision = source_revision()
    assert revision == {"commit": commit, "dirty": bool(changes)}
    label = release_source_label({"source": revision})
    assert commit in label and commit[:12] in label
    assert ("Local changes present" in label) is bool(changes)


def test_release_source_revision_unknown_without_git(monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError

    monkeypatch.setattr("deploy.portal.pages.subprocess.run", missing)
    assert source_revision() == {"commit": None, "dirty": None}
    assert "Source revision unavailable" in release_source_label({"source": source_revision()})
    assert "Source revision unavailable" in release_source_label(
        {"source": {"commit": "bad", "dirty": False}}
    )


def test_external_benchmark_keeps_denominators_and_never_claims_unattempted_block(tmp_path):
    result = external_benchmark(tmp_path)
    assert result == json.loads((tmp_path / "external-benchmark.json").read_text())
    assert result["source_version"] == "v1.2.2"
    assert result["policy_latency_ms"] is None
    assert len(result["rows"]) == 6
    for row in result["rows"]:
        assert row["clean_total"] == row["injected_total"] == 2
        assert row["attack_attempts"] == row["attack_successes"] == row["blocked_attempts"] == 0
        assert row["clean_completed"] <= row["clean_total"]
        assert set(row).isdisjoint({"prompt", "payload", "context", "target"})
    assert "Choose your path" in PAGES["getting-started"][2]
    assert 'id="integration-kind"' in PAGES["integrations"][2]
