import hashlib
import json

import pytest

from deploy.portal.installers import native_links
from deploy.portal.pages import benchmarks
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
