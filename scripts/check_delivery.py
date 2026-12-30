"""Exercise real loopback delivery using only temporary data on POSIX."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agentshield.setup_delivery import initialize  # noqa: E402

sent = []


class Receiver(BaseHTTPRequestHandler):
    def do_POST(self):
        sent.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(202)
        self.end_headers()


with (
    tempfile.TemporaryDirectory() as temp,
    HTTPServer(("127.0.0.1", 0), Receiver) as receiver,
    socket.socket() as sock,
):
    threading.Thread(target=receiver.serve_forever, daemon=True).start()
    root = Path(temp) / "live"
    initialize(
        root,
        "pilot",
        "writer",
        "reviewer",
        {"kind": "webhook", "url": f"http://127.0.0.1:{receiver.server_port}/test"},
        10,
    )
    sock.bind(("127.0.0.1", 0))
    url = f"http://127.0.0.1:{sock.getsockname()[1]}"
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "agentshield.local:app",
            "--fd",
            str(sock.fileno()),
            "--log-level",
            "error",
        ],
        env=dict(os.environ, HOME=temp, AGENTSHIELD_OUTBOX=str(root)),
        pass_fds=(sock.fileno(),),
    )
    try:
        with sync_playwright() as pw:
            for name, w in [("chromium", 1320), ("firefox", 390), ("webkit", 780)]:
                ident = str(uuid.uuid4())
                message = "Synthetic shipping update " + name
                for _ in range(50):
                    try:
                        urllib.request.urlopen(url + "/health")
                        break
                    except OSError:
                        time.sleep(0.1)
                req = urllib.request.Request(
                    url + "/outbox/requests",
                    json.dumps({"message": message, "id": ident}).encode(),
                    {
                        "Content-Type": "application/json",
                        "Authorization": "Bearer " + (root / "agent.key").read_text(),
                    },
                )
                assert json.load(urllib.request.urlopen(req))["status"] == "pending"
                b = getattr(pw, name).launch()
                p = b.new_page(viewport={"width": w, "height": 960})
                p.set_default_timeout(5000)
                p.on("pageerror", lambda e: print(e))
                p.on("dialog", lambda dialog: dialog.accept())
                p.goto(url + "/#deliveries")
                p.fill("#delivery-key", (root / "operator.key").read_text())
                p.click("#delivery-login button")
                expect(p.locator("#delivery-list")).to_contain_text(message)
                assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"), name
                print(name, w, flush=True)
                p.get_by_text("Approve & send", exact=True).click()
                expect(p.locator("#delivery-list")).not_to_contain_text(message)
                assert sent[-1] == {"request_id": ident, "message": message}
                expect(p.locator("#delivery-outcome")).to_contain_text(ident)
                expect(p.locator("#delivery-outcome")).to_contain_text("not proof of delivery")
                if name == "chromium":
                    # Keep all fault injection on synthetic loopback proposals. A
                    # hanging header or body must not leave approval enabled, but
                    # emergency pause must still work even when the queue is stale.
                    pending = str(uuid.uuid4())
                    agent_headers = {"Authorization": "Bearer " + (root / "agent.key").read_text()}
                    op_headers = {"Authorization": "Bearer " + (root / "operator.key").read_text()}
                    assert (
                        p.request.post(
                            url + "/outbox/requests",
                            headers=agent_headers,
                            data={"id": pending, "message": "Synthetic timeout test"},
                        ).status
                        == 201
                    )
                    p.click("#delivery-refresh")
                    expect(p.get_by_text("Approve & send", exact=True)).to_be_enabled()

                    def stall(mode):
                        p.evaluate(
                            """mode=>{
                            const original=window.fetch;
                            window.fetch=(input, options)=>{
                                const path=String(input);
                                if(path.includes('/outbox/control/pause')) window.fetch=original;
                                if(path.includes('/outbox/requests/page?')) {
                                    return mode==='headers' ? new Promise(()=>{}) :
                                      Promise.resolve({status:200,ok:true,json:()=>new Promise(()=>{})});
                                }
                                return original(input,options);
                            };
                        }""",
                            mode,
                        )
                        p.click("#delivery-refresh")
                        expect(p.locator("#delivery-error")).to_contain_text(
                            "timed out", timeout=16000
                        )
                        expect(p.locator("#delivery-stop")).to_have_text("Pause & revoke")
                        expect(p.locator("#delivery-stop")).to_be_enabled()

                    stall("headers")
                    expect(p.get_by_text("Approve & send", exact=True)).to_be_disabled()
                    p.click("#delivery-stop")
                    expect(p.locator("#delivery-outcome")).to_contain_text("paused")
                    expect(p.locator("#delivery-stop")).to_have_text("Resume")
                    assert (
                        p.request.get(
                            url + "/outbox/requests/" + pending + "/receipt", headers=agent_headers
                        ).json()["status"]
                        == "revoked"
                    )

                    # With stale paused state, refuse to guess that Resume is
                    # safe. The only available emergency mutation is another pause.
                    stall("body")
                    p.click("#delivery-stop")
                    expect(p.locator("#delivery-stop")).to_have_text("Resume")
                    assert p.request.get(url + "/outbox/requests", headers=op_headers).json()[
                        "paused"
                    ]
                    p.click("#delivery-stop")
                    expect(p.locator("#delivery-stop")).to_have_text("Pause & revoke")

                    # Auth failures must immediately clear review text and lock
                    # the console, even if the response body isn't useful.
                    p.route(
                        "**/outbox/requests/page?*",
                        lambda route: route.fulfill(status=401, body="expired"),
                        times=1,
                    )
                    expect(p.locator("#delivery-board")).to_be_hidden(timeout=7000)
                    expect(p.locator("#delivery-login")).to_be_visible()
                    expect(p.locator("#delivery-list")).to_be_empty()
                    p.fill("#delivery-key", (root / "operator.key").read_text())
                    p.click("#delivery-login button")
                    expect(p.locator("#delivery-board")).to_be_visible()
                p.click("#delivery-lock")
                expect(p.locator("#delivery-board")).to_be_hidden()
                b.close()
            assert len(sent) == 3
    finally:
        process.terminate()
        process.wait()
        receiver.shutdown()
