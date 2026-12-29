import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import httpx
import pytest

from agentshield import delivery


@pytest.fixture
def receiver():
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append((self.path, dict(self.headers), body))
            self.send_response(int(self.path.removeprefix("/")))
            self.send_header("Location", "/201")
            self.send_header("Content-Length", "100000000")
            self.end_headers()

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=lambda: server.serve_forever(poll_interval=0.01))
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", received
        finally:
            server.shutdown()
            thread.join()


@pytest.mark.parametrize(
    ("status", "outcome"),
    [(201, "accepted"), (302, "unknown"), (400, "rejected"), (409, "unknown"), (500, "unknown")],
)
def test_webhook_uses_one_request_and_ignores_proxy_and_body(
    receiver, monkeypatch, status, outcome
):
    base_url, received = receiver
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("NO_PROXY", "")
    config = {"kind": "webhook", "url": f"{base_url}/{status}", "token": "test-token"}
    assert delivery.send(config, "approval-1", "synthetic message") == outcome
    [(path, headers, body)] = received
    assert path == f"/{status}"
    assert headers["Idempotency-Key"] == "approval-1"
    assert headers["Authorization"] == "Bearer test-token"
    assert body == {"request_id": "approval-1", "message": "synthetic message"}


def test_email_pins_provider_and_sends_plain_text(monkeypatch):
    requests = []

    def handle(request):
        requests.append(request)
        return httpx.Response(202)

    original_client = httpx.Client

    def mock_client(**kwargs):
        assert kwargs["trust_env"] is False
        assert kwargs["follow_redirects"] is False
        assert kwargs["timeout"].connect > 0
        return original_client(transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr(delivery.httpx, "Client", mock_client)
    config = {
        "kind": "email",
        "sender": "sender@example.test",
        "recipient": "recipient@example.test",
        "token": "test-token",
    }
    assert delivery.send(config, "approval-2", "<synthetic>") == "accepted"
    [request] = requests
    assert str(request.url) == "https://api.resend.com/emails"
    assert request.method == "POST"
    assert request.headers["Authorization"] == "Bearer test-token"
    assert request.headers["Idempotency-Key"] == "approval-2"
    assert json.loads(request.content) == {
        "from": "sender@example.test",
        "to": ["recipient@example.test"],
        "subject": "AgentShield approved message",
        "text": "<synthetic>",
    }


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8888/hook",
        "http://127.1:8888/hook",
        "http://2130706433:8888/hook",
        "https://secret-marker@example.test/hook",
        "https://example.test:secret-marker/hook",
        "https://example.test/#secret-marker",
        "https://example.test/\\secret-marker",
    ],
)
def test_invalid_destination_does_not_disclose_values(url):
    config = {"kind": "webhook", "url": url, "token": "secret-marker"}
    with pytest.raises(ValueError) as error:
        delivery.validate(config)
    assert "secret-marker" not in str(error.value)
    assert delivery.send(config, "approval-3", "synthetic message") == "rejected"


def test_transport_error_is_unknown_without_retry(monkeypatch):
    attempts = []

    def handle(request):
        attempts.append(request)
        raise httpx.ReadTimeout("provider diagnostics")

    original_client = httpx.Client

    def mock_client(**kwargs):
        return original_client(transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr(delivery.httpx, "Client", mock_client)
    config = {"kind": "webhook", "url": "https://example.test"}
    assert delivery.send(config, "approval-4", "synthetic message") == "unknown"
    assert len(attempts) == 1
