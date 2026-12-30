"""Create portable, platform-specific lab ZIPs from the verified submission."""

import hashlib
import json
from copy import copy
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

PLATFORMS = {
    "macOS": ("Apple silicon", "macOS-arm64", "command", "agentshield"),
    "Windows": ("Windows 10 or 11 · x64", "Windows-x64", "bat", "agentshield.exe"),
}


def lab_downloads(dist, source=Path("submission/AgentShield.zip")):
    # Source-only checkouts can still build the Python dashboard independently.
    if not source.exists():
        return {}
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    if source.with_suffix(".zip.sha256").read_text().split() != [digest, source.name]:
        raise ValueError("Submission ZIP checksum mismatch")
    downloads = {}
    with ZipFile(source) as bundle:
        manifest = json.loads(bundle.read("AgentShield/evidence/manifest.signed"))
        shared = [
            "agentshield/site/OFL.txt",
            "agentshield/web/app.js",
            "evidence/judge.pub",
            "evidence/manifest.signed",
            *("evidence/" + name for name in manifest["evidence"]),
        ]
        for system, (architecture, slug, extension, binary) in PLATFORMS.items():
            launcher = "Start AgentShield." + extension
            name = f"AgentShield-{slug}.zip"
            temp = dist / name
            with ZipFile(temp, "w") as output:
                for item in [launcher, "bin/" + binary, *shared]:
                    path = "AgentShield/" + item
                    info = copy(bundle.getinfo(path))
                    if (
                        ".." in Path(item).parts
                        or (info.external_attr >> 16) & 0o170000 != 0o100000
                    ):
                        raise ValueError(f"Unexpected archive entry: {path}")
                    if (
                        item == launcher
                        and system == "macOS"
                        and not info.external_attr >> 16 & 0o100
                    ):
                        raise ValueError("macOS launcher is not executable")
                    output.writestr(info, bundle.read(path), compress_type=ZIP_DEFLATED)
            sha = hashlib.sha256(temp.read_bytes()).hexdigest()
            directory = dist / sha[:16]
            directory.mkdir(exist_ok=True)
            target = temp.replace(directory / name)
            target.with_suffix(".zip.sha256").write_text(f"{sha}  {name}\n", newline="\n")
            downloads[system] = {
                "archive": "/" + target.relative_to(dist).as_posix(),
                "sha256": sha,
                "bytes": target.stat().st_size,
                "launcher": launcher,
                "architecture": architecture,
            }
    return downloads


LOGOS = {
    "Windows": "M1 4.2 10 3v8.2H1zm10.2-1.4L23 1v10.2H11.2zM1 12.4h9v8.3l-9-1.3zm10.2 0H23V23l-11.8-2.1z",
    "macOS": (
        "M17.1.5c.1 1.5-.5 2.9-1.4 3.9-.9 1-2.3 1.8-3.7 1.7-.2-1.4.5-2.9 1.4-3.9"
        "C14.3 1.3 15.9.5 17.1.5ZM20.9 8.3a5.4 5.4 0 0 0-4.6-2.4c-1.8 0-3.2 1.1-4.2 1.1"
        "-1.1 0-2.5-1-4.1-1a6 6 0 0 0-5.2 3.2C.5 13.1 2.4 18.3 4.5 21.3"
        "c1 1.4 2 2.4 3.3 2.3 1.4 0 1.9-.9 4-.9 2 0 2.6.9 4 .9 1.5 0 2.5-1.1 3.5-2.6"
        "a15 15 0 0 0 2.1-4.3 5.1 5.1 0 0 1-.5-8.4Z"
    ),
}


def download_panel(downloads):
    options = []
    for system, logo in LOGOS.items():
        data = downloads[system]
        href = data["archive"]
        options.append(f"""
          <section data-system="{system}">
            <h3>
              <svg aria-hidden="true" viewBox="0 0 24 24" fill="currentColor"><path d="{logo}"/></svg>
              {system}
            </h3>
            <a class="lab-file" href="{href}" download aria-label="Download {data["architecture"]} · ZIP · {data["bytes"] / 1_000_000:.1f} MB for {system}" aria-describedby="build-{system}">
              <strong>Download</strong>
              <span id="build-{system}">{data["architecture"]} · ZIP · {data["bytes"] / 1_000_000:.1f} MB</span>
              <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                <path d="M12 3v12m-5-5 5 5 5-5M3 16v4h18v-4"/>
              </svg>
            </a>
            <p>Extract and open <strong>{data["launcher"]}</strong></p>
            <a class="lab-hash" href="{href}.sha256" aria-label="{system} SHA-256 checksum">SHA-256 checksum</a><code class="digest">{data["sha256"]}</code>
          </section>""")
    return f"""
        <article id="lab-downloads">
          <h2>Offline Lab</h2>
          <p>Run simulations and export signed traces. No Python, account or model key required.</p>
          <p class="warning">Unsigned previews, not production installers · Check your processor before downloading.</p><section class="lab-options" aria-label="Choose your computer">{"".join(options)}</section>
          <p>Keep the terminal open while you use the lab in your browser. Local simulations only. If your OS blocks the unsigned preview, keep its protections enabled and <a href="/try">use the browser demo</a>.</p>
        </article>"""
