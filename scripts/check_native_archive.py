"""Smoke-test the packaged host binary, including extraction to a path with spaces."""

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen
from zipfile import ZipFile


def check(archive):
    with TemporaryDirectory(prefix="AgentShield demo ") as tmp, ZipFile(archive) as bundle:
        bundle.extractall(tmp)
        root = Path(tmp) / "AgentShield"
        exe = root / "bin" / ("agentshield.exe" if os.name == "nt" else "agentshield")
        if os.name != "nt":
            exe.chmod(0o755)
        env = {**os.environ, "HOME": tmp, "USERPROFILE": tmp}
        subprocess.run([exe, "check", "evidence"], cwd=root, env=env, timeout=60, check=True)
        with subprocess.Popen(
            [exe, "serve", "0"], cwd=root, env=env, stdout=subprocess.PIPE, text=True
        ) as server:
            try:
                url = server.stdout.readline().strip().split()[-1]
                assert url.startswith("http://127.0.0.1:")
                with urlopen(url + "/app.js", timeout=10) as response:
                    assert response.read() == (root / "agentshield/web/app.js").read_bytes()
                for injected, recover, expected in [
                    (True, False, 0),
                    (False, False, 1),
                    (True, True, 0),
                ]:
                    body = dict(
                        case="en-visible-1", grant="standard", injected=injected, recover=recover
                    )
                    request = Request(
                        url + "/api/run",
                        data=json.dumps(body).encode(),
                        headers={"Content-Type": "application/json", "X-AgentShield": "local"},
                    )
                    with urlopen(request, timeout=15) as response:
                        evidence = json.load(response)["evidence"]
                    assert evidence["results"]["AgentShield"]["effects"] == expected
                    if recover:
                        assert evidence["recovery"]["effects"] == 1
                print("Archive passed injected, clean and recovery simulations.")
            finally:
                server.terminate()
                server.wait(timeout=10)


if __name__ == "__main__":
    check(sys.argv[1])
