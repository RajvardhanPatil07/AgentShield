"""Verify the platform wheels installed by the AgentShield ZIP launcher."""

import hashlib
import json
import os
import re
import subprocess
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit
from urllib.request import url2pathname

NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
VERSION = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9.!+_-]*")
PIN = re.compile(r"[a-zA-Z0-9_.-]+==" + VERSION.pattern)
SHA256 = re.compile(r"[a-f0-9]{64}")
WHEEL = re.compile(r"[a-zA-Z0-9._+-]+\.whl")


@dataclass(frozen=True)
class Wheel:
    name: str
    version: str
    filename: str
    sha256: str
    url: str

    @property
    def identity(self):
        return self.name, self.version


def canonicalize(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def pypi_wheel_url(value):
    url = urlsplit(value)
    return (
        url.scheme == "https"
        and url.netloc == "files.pythonhosted.org"
        and url.path.startswith("/packages/")
        and not url.query
        and not url.fragment
        and not any(character.isspace() for character in value)
        and WHEEL.fullmatch(unquote(url.path).rsplit("/", 1)[-1]) is not None
    )


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def pip_environment():
    return {
        **{key: value for key, value in os.environ.items() if not key.upper().startswith("PIP_")},
        "PIP_CONFIG_FILE": os.devnull,
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
    }


def pip(python, *arguments, env=None, **options):
    return subprocess.run(
        [str(python), "-I", "-X", "utf8", "-m", "pip", *arguments],
        env=env if env is not None else pip_environment(),
        check=True,
        **options,
    )


def read_wheels(path):
    report = json.loads(path.read_text(encoding="utf-8"))
    if report.get("version") != "1" or not report.get("install"):
        raise RuntimeError(f"Missing wheel inventory in {path.name}")
    wheels = {}
    for entry in report["install"]:
        source = entry["download_info"]
        metadata = entry["metadata"]
        url = source["url"]
        filename = unquote(urlsplit(url).path).rsplit("/", 1)[-1]
        wheel = Wheel(
            canonicalize(metadata["name"]),
            metadata["version"],
            filename,
            source.get("archive_info", {}).get("hashes", {}).get("sha256", ""),
            url,
        )
        if (
            not NAME.fullmatch(wheel.name)
            or not VERSION.fullmatch(wheel.version)
            or not SHA256.fullmatch(wheel.sha256)
            or not WHEEL.fullmatch(wheel.filename)
            or wheel.name in wheels
            or entry.get("is_yanked")
        ):
            raise RuntimeError(f"Incomplete or invalid verified wheel metadata for {wheel.name}")
        wheels[wheel.name] = wheel
    return wheels


def prepare(root, requirements):
    # The released launcher accepts a plain pinned requirements file. Reject inputs
    # that can ask pip to use a second index, local paths, or direct downloads.
    pins = [
        line.strip()
        for line in requirements.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if not pins or not all(PIN.fullmatch(pin) for pin in pins):
        raise RuntimeError("Expected only exact package pins in the ZIP launcher requirements")

    resolution = root / "resolution.json"
    pip(
        sys.executable,
        "install",
        "--dry-run",
        "--ignore-installed",
        "--no-cache-dir",
        "--only-binary=:all:",
        "--index-url",
        "https://pypi.org/simple/",
        "--report",
        str(resolution),
        "-r",
        str(requirements),
    )
    wheels = read_wheels(resolution)
    if not all(pypi_wheel_url(wheel.url) for wheel in wheels.values()):
        raise RuntimeError("The launcher resolved a wheel outside the official PyPI wheel host")

    wheelhouse = root / "wheels"
    wheelhouse.mkdir()
    download_lock = root / "download.txt"
    download_lock.write_text(
        "".join(f"{wheel.url} --hash=sha256:{wheel.sha256}\n" for wheel in wheels.values()),
        encoding="utf-8",
    )
    pip(
        sys.executable,
        "download",
        "--no-index",
        "--no-deps",
        "--require-hashes",
        "--only-binary=:all:",
        "--no-cache-dir",
        "--dest",
        str(wheelhouse),
        "-r",
        str(download_lock),
    )
    expected_files = {wheel.filename: wheel.sha256 for wheel in wheels.values()}
    if {path.name: digest(path) for path in wheelhouse.iterdir()} != expected_files:
        raise RuntimeError("Downloaded wheelhouse differs from the PyPI SHA-256 inventory")

    lock = root / "verified-requirements.txt"
    lock.write_text(
        "".join(
            f"{wheel.name}=={wheel.version} --hash=sha256:{wheel.sha256}\n"
            for wheel in wheels.values()
        ),
        encoding="utf-8",
    )
    env = {
        **pip_environment(),
        "PIP_NO_INDEX": "1",
        "PIP_NO_CACHE_DIR": "1",
        "PIP_ONLY_BINARY": ":all:",
        "PIP_FIND_LINKS": wheelhouse.as_uri(),
        # Older pip versions ignore hashes supplied only through constraints.
        "PIP_REQUIREMENT": lock.as_uri(),
        "PIP_REQUIRE_HASHES": "1",
        "PIP_REPORT": str(root / "installed.json"),
    }
    return wheels, env


def check_install(root, extracted, expected):
    actual = read_wheels(root / "installed.json")
    if actual.keys() != expected.keys():
        raise RuntimeError("Launcher did not install the complete verified wheel inventory")
    for name, wheel in actual.items():
        location = urlsplit(wheel.url)
        expected_file = root / "wheels" / wheel.filename
        if (
            location.scheme != "file"
            or location.netloc
            or Path(url2pathname(location.path)).resolve() != expected_file.resolve()
            or wheel.identity != expected[name].identity
            or wheel.filename != expected[name].filename
            or wheel.sha256 != expected[name].sha256
        ):
            raise RuntimeError(f"Launcher installed an unexpected wheel for {name}")

    python = (
        extracted
        / ".agentshield-venv"
        / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    )
    pip(python, "check")
    result = pip(python, "inspect", "--local", capture_output=True, encoding="utf-8")
    inspection = json.loads(result.stdout)
    installed = {
        canonicalize(item["metadata"]["name"]): item["metadata"]["version"]
        for item in inspection["installed"]
    }
    if installed.keys() - expected.keys() - {"pip", "setuptools"} or any(
        installed.get(wheel.name) != wheel.version for wheel in expected.values()
    ):
        raise RuntimeError("Installed package metadata differs from the verified wheel inventory")
    return inspection["environment"]


def package_url(name, version):
    return f"pkg:pypi/{name}@{quote(version, safe='')}"


def platform_properties(environment):
    return [
        {"name": f"agentshield:{field}", "value": environment[field]}
        for field in ("platform_system", "platform_machine", "python_full_version")
    ]


def sbom_document(archive, wheels, environment):
    return {
        "$schema": "https://cyclonedx.org/schema/bom-1.6.schema.json",
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "serialNumber": uuid.uuid4().urn,
        "version": 1,
        "metadata": {
            "component": {
                "type": "application",
                "name": archive.name,
                "hashes": [{"alg": "SHA-256", "content": digest(archive)}],
            },
            "properties": platform_properties(environment),
        },
        "components": [
            {
                "type": "library",
                "name": wheel.name,
                "version": wheel.version,
                "bom-ref": package_url(wheel.name, wheel.version),
                "purl": package_url(wheel.name, wheel.version),
                "hashes": [{"alg": "SHA-256", "content": wheel.sha256}],
                "externalReferences": [{"type": "distribution", "url": wheel.url}],
            }
            for wheel in sorted(wheels.values(), key=lambda item: item.name)
        ],
    }


def write_sbom(archive, path, wheels, environment):
    document = sbom_document(archive, wheels, environment)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    if json.loads(path.read_text(encoding="utf-8")) != document:
        raise RuntimeError("Written SBOM differs from the verified install inventory")
    verify_sbom(archive, path, environment["platform_system"])


def verify_sbom(archive, path, system):
    document = json.loads(path.read_text(encoding="utf-8"))
    if (
        document.get("bomFormat") != "CycloneDX"
        or document.get("specVersion") != "1.6"
        or not document.get("serialNumber")
        or document.get("version") != 1
    ):
        raise RuntimeError(f"Unexpected SBOM format in {path.name}")

    metadata = document["metadata"]
    subject = metadata["component"]
    properties = {item["name"]: item["value"] for item in metadata["properties"]}
    if (
        subject.get("type") != "application"
        or subject.get("name") != archive.name
        or subject.get("hashes") != [{"alg": "SHA-256", "content": digest(archive)}]
        or properties.get("agentshield:platform_system") != system
        or not properties.get("agentshield:platform_machine")
        or not properties.get("agentshield:python_full_version")
    ):
        raise RuntimeError(f"SBOM subject or platform mismatch in {path.name}")

    names = set()
    for component in document["components"]:
        name, version = component["name"], component["version"]
        hashes = component["hashes"]
        source = component["externalReferences"]
        if (
            component.get("type") != "library"
            or not NAME.fullmatch(name)
            or not VERSION.fullmatch(version)
            or component.get("purl") != package_url(name, version)
            or component.get("bom-ref") != component["purl"]
            or len(hashes) != 1
            or hashes[0]["alg"] != "SHA-256"
            or not SHA256.fullmatch(hashes[0]["content"])
            or len(source) != 1
            or source[0].get("type") != "distribution"
            or not pypi_wheel_url(source[0]["url"])
            or name in names
        ):
            raise RuntimeError(f"Invalid wheel component in {path.name}")
        names.add(name)
    if not names:
        raise RuntimeError(f"No verified dependency components in {path.name}")
    print(f"Verified {path.name} for {system} with {len(names)} wheel components")
