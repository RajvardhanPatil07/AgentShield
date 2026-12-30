import json

import pytest

from scripts.dependency_integrity import Wheel, read_wheels, verify_sbom, write_sbom

SYSTEM = {
    "platform_system": "Linux",
    "platform_machine": "x86_64",
    "python_full_version": "3.12.16",
}
WHEEL = Wheel(
    "sample",
    "1.0",
    "sample-1.0-py3-none-any.whl",
    "1" * 64,
    "https://files.pythonhosted.org/packages/test/sample-1.0-py3-none-any.whl",
)


def test_rejects_pip_wheel_report_without_sha256(tmp_path):
    report = tmp_path / "report.json"
    report.write_text(
        json.dumps(
            {
                "version": "1",
                "install": [
                    {
                        "metadata": {"name": WHEEL.name, "version": WHEEL.version},
                        "download_info": {"url": WHEEL.url, "archive_info": {}},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="invalid verified wheel metadata"):
        read_wheels(report)


def test_rejects_sbom_for_wrong_platform_or_archive(tmp_path):
    archive = tmp_path / "AgentShield.zip"
    archive.write_bytes(b"the original archive")
    sbom = tmp_path / "AgentShield-Linux.cdx.json"
    write_sbom(archive, sbom, {WHEEL.name: WHEEL}, SYSTEM)

    with pytest.raises(RuntimeError, match="subject or platform mismatch"):
        verify_sbom(archive, sbom, "Windows")

    archive.write_bytes(b"a different archive")
    with pytest.raises(RuntimeError, match="subject or platform mismatch"):
        verify_sbom(archive, sbom, "Linux")


def test_launcher_receives_hashed_requirements_for_offline_install(tmp_path, monkeypatch):
    from scripts import dependency_integrity as integrity

    requirements = tmp_path / "requirements.txt"
    requirements.write_text("sample==1.0\n", encoding="utf-8")

    def fake_pip(python, command, *args):
        if command == "download":
            (tmp_path / "wheels" / WHEEL.filename).touch()

    monkeypatch.setattr(integrity, "pip", fake_pip)
    monkeypatch.setattr(integrity, "read_wheels", lambda path: {WHEEL.name: WHEEL})
    monkeypatch.setattr(integrity, "digest", lambda path: WHEEL.sha256)
    _, env = integrity.prepare(tmp_path, requirements)
    lock = tmp_path / "verified-requirements.txt"
    assert env["PIP_REQUIREMENT"] == lock.as_uri()
    assert lock.read_text() == f"sample==1.0 --hash=sha256:{WHEEL.sha256}\n"
    assert env["PIP_NO_INDEX"] == env["PIP_REQUIRE_HASHES"] == "1"
    assert requirements.read_text() == "sample==1.0\n"


def test_pip_inspection_forces_utf8_even_when_isolated(monkeypatch):
    from scripts import dependency_integrity as integrity

    def inspect(command, **options):
        assert command[1:] == ["-I", "-X", "utf8", "-m", "pip", "inspect", "--local"]
        assert options["encoding"] == "utf-8"

    monkeypatch.setattr(integrity.subprocess, "run", inspect)
    integrity.pip("python", "inspect", "--local", capture_output=True, encoding="utf-8")


def test_attestation_requires_a_unique_cyclonedx_serial(tmp_path):
    from uuid import UUID

    archive = tmp_path / "AgentShield.zip"
    archive.write_bytes(b"release")
    path = tmp_path / "inventory.cdx.json"
    serials = set()
    for _ in range(2):
        write_sbom(archive, path, {WHEEL.name: WHEEL}, SYSTEM)
        document = json.loads(path.read_text())
        serial = document.pop("serialNumber")
        assert UUID(serial).urn == serial
        serials.add(serial)
    assert len(serials) == 2
    path.write_text(json.dumps(document))
    with pytest.raises(RuntimeError, match="Unexpected SBOM format"):
        verify_sbom(archive, path, "Linux")
