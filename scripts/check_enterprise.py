"""Exercise the enterprise console and HTTPS adapters entirely on loopback."""

import json
import os
import socket
import ssl
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
import jwt
import uvicorn
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric import rsa
from playwright.sync_api import sync_playwright

from agentshield.enterprise import create_app


def verify(folder):
    cert = folder / "server.crt"
    key = folder / "server.key"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=127.0.0.1",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ],
        check=True,
        stderr=subprocess.PIPE,
    )
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    trusted = ssl.create_default_context(cafile=str(cert))
    signer = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(signer.public_key()))
    received = []
    events = []

    class Receiver(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, data):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(data).encode())

        def do_GET(self):
            assert self.path == "/keys"
            self.reply({"keys": [dict(jwk, kid="k", use="sig", alg="RS256")]})

        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/audit":
                assert self.headers["Authorization"] == "Bearer " + "a" * 24
                events.extend(e["state"] for e in data["events"])
                self.reply({"acknowledged": [e["event_id"] for e in data["events"]]})
            else:
                assert self.path == "/hook" and "sending" in events
                assert self.headers["Authorization"] == "Bearer " + "p" * 24
                received.append(data)
                self.reply({})

    with ThreadingHTTPServer(("127.0.0.1", 0), Receiver) as receiver, socket.socket() as sock:
        receiver.socket = ctx.wrap_socket(receiver.socket, server_side=True)
        threading.Thread(target=receiver.serve_forever, daemon=True).start()
        sock.bind(("127.0.0.1", 0))
        origin = f"https://127.0.0.1:{sock.getsockname()[1]}"
        issuer = f"https://127.0.0.1:{receiver.server_port}"
        config = dict(
            origin=origin,
            tenant="team",
            issuer=issuer,
            audience="queue",
            jwks_url=issuer + "/keys",
            audit_url=issuer + "/audit",
            destination=dict(kind="webhook", url=issuer + "/hook"),
            daily_limit=4,
        )
        for name in ("state", "secrets"):
            path = folder / name
            path.mkdir(mode=0o700)
            os.environ["AGENTSHIELD_" + name.upper()] = str(path)
        for name, value in {
            "config.json": json.dumps(config),
            "storage.key": Fernet.generate_key().decode(),
            "provider.token": "p" * 24,
            "audit.token": "a" * 24,
        }.items():
            p = path / name
            p.write_text(value)
            p.chmod(0o600)

        def token(role):
            now = int(time.time())
            return jwt.encode(
                dict(
                    iss=issuer,
                    aud="queue",
                    sub=role,
                    tenant_id="team",
                    agentshield_role=role,
                    iat=now,
                    exp=now + 180,
                ),
                signer,
                algorithm="RS256",
                headers={"kid": "k", "typ": "at+jwt"},
            )

        original = httpx.Client
        server = uvicorn.Server(
            uvicorn.Config(
                create_app(),
                ssl_keyfile=str(key),
                ssl_certfile=str(cert),
                proxy_headers=False,
                log_level="warning",
                ws="none",
            )
        )
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        with (
            patch.object(httpx, "Client", lambda **kw: original(verify=trusted, **kw)),
            original(verify=trusted, base_url=origin, trust_env=False) as client,
        ):
            thread.start()
            try:
                for _ in range(100):
                    if server.started and client.get("/readyz").is_success:
                        break
                    time.sleep(0.1)
                else:
                    raise RuntimeError("Service unavailable")
                with sync_playwright() as pw:
                    for engine, width in [(pw.chromium, 1280), (pw.firefox, 390), (pw.webkit, 768)]:
                        ident = str(uuid4())
                        message = "Review the team schedule"
                        client.post(
                            "/outbox/requests",
                            headers={"Authorization": "Bearer " + token("agent")},
                            json={"id": ident, "message": message},
                        ).raise_for_status()
                        browser = engine.launch()
                        page = browser.new_page(
                            ignore_https_errors=True, viewport={"width": width, "height": 850}
                        )
                        page.set_default_timeout(6500)
                        page.on("dialog", lambda d: d.accept())
                        page.goto(origin)
                        page.fill("#delivery-key", token("operator"))
                        page.get_by_text("Unlock queue").click()
                        page.get_by_text(message).wait_for()
                        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                        page.get_by_text("Approve & send").click()
                        page.locator("#delivery-list article b").first.wait_for()
                        page.locator("#delivery-list pre").wait_for(state="detached")
                        assert received[-1] == {"request_id": "team:" + ident, "message": message}
                        page.click("#delivery-lock")
                        assert not page.locator("#delivery-board").is_visible()
                        browser.close()
                        print(engine.name, width, "HTTPS approval passed")
                assert len(received) == 3
            finally:
                server.should_exit = True
                thread.join(10)
                receiver.shutdown()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        verify(Path(root))
