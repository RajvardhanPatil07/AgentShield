"""Read-only monitor. Exit nonzero on unavailable pages or mismatched downloads."""

import hashlib
import re
import sys
from urllib.parse import urlsplit

import httpx


def probe(origin):
    with httpx.Client(base_url=origin, timeout=15) as client:

        def get(path):
            response = client.get(path)
            response.raise_for_status()
            return response

        html = get("/").text
        assert 'id="send-demo"' in html
        assert 'href="/try"' in html and 'name="google-site-verification"' in html
        assert 'id="engine"' in get("/try").text
        cases = get("/sandbox-data.json").json()["cases"]
        assert cases["private"]["results"]["AgentShield"]["effects"] == 0
        assert cases["public"]["results"]["AgentShield"]["outcome"] == "completed"
        assert 'id="auth"' in get("/account").text
        assert len(get("/scenarios.json").json()) == 68
        assert get("/security-checks.json").json()["passed"] == 8
        manifest = get("/release.json").json()
        source = manifest["source"]
        if source["commit"] is None:
            assert source["dirty"] is None
        else:
            assert re.fullmatch(r"[0-9a-f]{40}", source["commit"])
            assert isinstance(source["dirty"], bool)
            assert source["commit"] in html
            assert source["commit"] in get("/status").text
        for item in [manifest, *manifest.get("platforms", {}).values()]:
            path = item["archive"]
            if urlsplit(path).netloc or not path.startswith("/") or path not in html:
                raise ValueError("Unexpected archive URL")
            digest = hashlib.sha256(get(path).content).hexdigest()
            assert digest == item["sha256"] == get(path + ".sha256").text.split()[0]
        print("Public pages, fixtures and download verified")


if __name__ == "__main__":
    probe(sys.argv[1])
