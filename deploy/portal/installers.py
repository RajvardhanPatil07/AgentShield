"""Attach only explicitly reviewed native artifacts to a local candidate."""

import hashlib
import json
import os
import re
from html import escape
from pathlib import Path
from shutil import copyfile

PLATFORMS = {
    "mac-arm64": ("macOS · Apple silicon", ".pkg"),
    "mac-x64": ("macOS · Intel", ".pkg"),
    "windows-x64": ("Windows · x64", ".exe"),
    "linux-x64": ("Linux · Debian x64", ".deb"),
    "linux-arm64": ("Linux · Debian ARM64", ".deb"),
}


def native_links(dist):
    manifest = os.getenv("REVIEWED_INSTALLERS")
    if not manifest:
        return ""
    source = Path(manifest)
    links = []
    for platform, entry in json.loads(source.read_text()).items():
        label, ext = PLATFORMS[platform]
        name = entry["filename"]
        if (
            not re.fullmatch(r"AgentShield-Lab-[A-Za-z0-9.-]+", name)
            or not name.endswith(ext)
            or "unsigned" in name.lower()
            or entry.get("signature_verified") is not True
        ):
            raise ValueError("Installer approval missing")
        path = source.parent / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("Invalid installer path")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != entry["sha256"]:
            raise ValueError("Installer changed after approval")
        target = dist / digest[:16] / name
        target.parent.mkdir(exist_ok=True)
        copyfile(path, target)
        target.with_suffix(ext + ".sha256").write_text(f"{digest}  {name}\n")
        href = "/" + str(target.relative_to(dist))
        links.append(
            f'<p><a href="{href}" download>{escape(label)}</a> · <a href="{href}.sha256">Checksum</a></p>'
        )
    return "".join(links)
