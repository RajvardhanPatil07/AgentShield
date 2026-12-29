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
