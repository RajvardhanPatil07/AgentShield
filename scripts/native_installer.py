"""Package the verified native lab for this host. No publishing or installation."""

import hashlib
import os
import platform
import plistlib
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
VERSION = tomllib.loads((ROOT / "crates/agentshield-app/Cargo.toml").read_text())["package"][
    "version"
]
ARCH = platform.machine().lower()
NAME = f"AgentShield-Lab-{VERSION}-{platform.system()}-{ARCH}"
IDENTIFIER = "dev.pages.agentshield-incursion.lab"


def run(*args, **kwargs):
    subprocess.run(args, check=True, **kwargs)


def executable(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


def mac(stage, app):
    root = stage / "root"
    bundle = root / "AgentShield Lab.app"
    content = bundle / "Contents"
    content.mkdir(parents=True)
    shutil.move(app, content / "Resources")
    executable(
        content / "MacOS/AgentShield",
        """#!/bin/sh
set -eu
cd "$(dirname "$0")/../Resources"
./bin/agentshield check evidence
exec ./bin/agentshield open
""",
    )
    (content / "Info.plist").write_bytes(
        plistlib.dumps(
            dict(
                CFBundleName="AgentShield Lab",
                CFBundleExecutable="AgentShield",
                CFBundleIdentifier=IDENTIFIER,
                CFBundleVersion=VERSION,
                CFBundleShortVersionString=VERSION,
                CFBundlePackageType="APPL",
            )
        )
    )
    application = os.getenv("MAC_APPLICATION_IDENTITY")
    installer = os.getenv("MAC_INSTALLER_IDENTITY")
    if bool(application) != bool(installer):
        raise ValueError("Provide both Developer ID identities")
    out = DIST / (NAME + (".pkg" if installer else "-unsigned.pkg"))
    if application:
        for target in (content / "Resources/bin/agentshield", bundle):
            run(
                "codesign",
                "--force",
                "--timestamp",
                "--options",
                "runtime",
                "--sign",
                application,
                target,
            )
        run("codesign", "--verify", "--deep", "--strict", bundle)
    run(
        "pkgbuild",
        "--root",
        root,
        "--install-location",
        "/Applications",
        "--identifier",
        IDENTIFIER,
        "--version",
        VERSION,
        *(["--sign", installer] if installer else []),
        out,
    )
    expanded = stage / "expanded"
    run("pkgutil", "--expand-full", out, expanded)
    installed = next(expanded.rglob("AgentShield Lab.app")) / "Contents/Resources"
    run("./bin/agentshield", "check", "evidence", cwd=installed)
    if installer:
        run("pkgutil", "--check-signature", out)
    return out


def linux(stage, app):
    arch = {"aarch64": "arm64", "x86_64": "amd64"}[ARCH]
    root = stage / "root"
    (root / "opt").mkdir(parents=True)
    shutil.move(app, root / "opt/agentshield-lab")
    executable(
        root / "usr/bin/agentshield-lab",
        """#!/bin/sh
set -eu
cd /opt/agentshield-lab
./bin/agentshield check evidence
exec ./bin/agentshield open
""",
    )
    (root / "DEBIAN").mkdir()
    (root / "DEBIAN/control").write_text(f"""Package: agentshield-lab
Version: {VERSION}
Architecture: {arch}
Maintainer: AgentShield <rajvardhanpatil1000@gmail.com>
Description: AgentShield native simulation workspace
""")
    out = DIST / (NAME + "-unsigned.deb")
    run("dpkg-deb", "--root-owner-group", "--build", root, out)
    run("dpkg-deb", "--info", out)
    return out


def windows(stage, app):
    setup = stage / "setup.iss"
    cert = os.getenv("WINDOWS_SIGNING_THUMBPRINT")
    file = NAME + ("" if cert else "-unsigned")
    setup.write_text(f'''[Setup]
AppId={IDENTIFIER}
AppName=AgentShield Lab
AppVersion={VERSION}
DefaultDirName={{localappdata}}\\Programs\\AgentShield Lab
PrivilegesRequired=lowest
OutputDir={DIST}
OutputBaseFilename={file}
[Files]
Source: "{app}\\*"; DestDir: "{{app}}"; Flags: recursesubdirs ignoreversion
[Icons]
Name: "{{group}}\\AgentShield Lab"; Filename: "{{app}}\\Start AgentShield.bat"; WorkingDir: "{{app}}"
''')
    out = DIST / (file + ".exe")
    run("iscc", setup)
    if cert:
        run("signtool", "sign", "/sha1", cert, "/fd", "SHA256", out)
        run("signtool", "verify", "/pa", out)
    return out


def build():
    archive = DIST / "AgentShield-native.zip"
    if (
        hashlib.sha256(archive.read_bytes()).hexdigest()
        != archive.with_suffix(".zip.sha256").read_text().split()[0]
    ):
        raise ValueError("Native bundle checksum mismatch")
    with tempfile.TemporaryDirectory() as folder:
        stage = Path(folder)
        with ZipFile(archive) as z:
            z.extractall(stage)
        app = stage / "AgentShield"
        if os.name != "nt":
            (app / "bin/agentshield").chmod(0o755)
            (app / "Start AgentShield.command").chmod(0o755)
        binary = "agentshield.exe" if os.name == "nt" else "agentshield"
        run(app / "bin" / binary, "check", "evidence", cwd=app)
        out = {"Darwin": mac, "Linux": linux, "Windows": windows}[platform.system()](stage, app)
        digest = hashlib.sha256(out.read_bytes()).hexdigest()
        Path(str(out) + ".sha256").write_text(f"{digest}  {out.name}\n")
        print(out)


if __name__ == "__main__":
    build()
