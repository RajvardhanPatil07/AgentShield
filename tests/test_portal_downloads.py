import hashlib
from zipfile import ZipFile, ZipInfo

import pytest

from deploy.portal.downloads import lab_downloads


def test_platform_archives(tmp_path):
    source = tmp_path / "AgentShield.zip"
    with ZipFile(source, "w") as bundle:
        for name in (
            "Start AgentShield.command",
            "Start AgentShield.bat",
            "bin/agentshield",
            "bin/agentshield.exe",
            "agentshield/site/OFL.txt",
            "agentshield/web/app.js",
            "evidence/judge.pub",
            "evidence/manifest.signed",
            "evidence/example.json",
            "submission/Presenter.md",
        ):
            info = ZipInfo("AgentShield/" + name)
            info.external_attr = 0o100755 << 16
            data = '{"evidence":{"example.json":"fixture"}}' if name.endswith(".signed") else name
            bundle.writestr(info, data)

    checksum = source.with_suffix(".zip.sha256")
    checksum.write_text("invalid  AgentShield.zip")
    with pytest.raises(ValueError, match="checksum"):
        lab_downloads(tmp_path, source)
    checksum.write_text(hashlib.sha256(source.read_bytes()).hexdigest() + "  AgentShield.zip")
    result = lab_downloads(tmp_path, source)
    assert set(result) == {"macOS", "Windows"}
    for system, item in result.items():
        path = tmp_path / item["archive"].lstrip("/")
        assert hashlib.sha256(path.read_bytes()).hexdigest() == item["sha256"]
        with ZipFile(path) as bundle:
            names = bundle.namelist()
            assert ("AgentShield/bin/agentshield.exe" in names) == (system == "Windows")
            assert ("AgentShield/bin/agentshield" in names) == (system == "macOS")
            assert ("AgentShield/Start AgentShield.command" in names) == (system == "macOS")
            assert ("AgentShield/Start AgentShield.bat" in names) == (system == "Windows")
            assert "AgentShield/submission/Presenter.md" not in names
            assert bundle.read("AgentShield/evidence/example.json") == b"evidence/example.json"
