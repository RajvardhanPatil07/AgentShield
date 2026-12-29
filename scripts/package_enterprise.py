"""Build a reproducible, allowlisted server distribution."""

import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

FILES = [
    *(
        "agentshield/" + name + ".py"
        for name in (
            "__init__",
            "core",
            "engines/__init__",
            "engines/reference",
            "engines/native",
            "privacy",
            "outbox",
            "delivery",
            "identity",
            "audit_sink",
            "enterprise",
            "recovery",
        )
    ),
    "agentshield/dashboard/deliveries.js",
    "agentshield/enterprise_ui/harbor-surface.css",
    "agentshield/site/inter.woff2",
    "agentshield/site/OFL.txt",
    "agentshield/enterprise_ui/index.html",
    "agentshield/enterprise_ui/style.css",
    "agentshield/enterprise_ui/app.js",
    "deploy/requirements.txt",
    "deploy/requirements.in",
    "deploy/agentshield.service",
    *(
        "docs/" + name + ".md"
        for name in ("enterprise", "systemd", "identity", "audit-sink", "recovery")
    ),
]


def build(output):
    root = Path(__file__).resolve().parents[1]
    output.mkdir(parents=True, exist_ok=True)
    target = output / "AgentShield-enterprise.zip"
    with ZipFile(target, "w") as bundle:
        for name in sorted(FILES):
            info = ZipInfo(name)
            info.external_attr = 0o100644 << 16
            bundle.writestr(info, (root / name).read_bytes(), compress_type=ZIP_DEFLATED)
    with ZipFile(target) as bundle:
        if bundle.testzip() or sorted(bundle.namelist()) != sorted(FILES):
            raise RuntimeError("Archive verification failed")
    checksum = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_suffix(".zip.sha256").write_text(f"{checksum}  {target.name}\n")
    return target


if __name__ == "__main__":
    print(build(Path("dist")))
