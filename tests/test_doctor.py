import json

import pytest

from agentshield.doctor import diagnose, main


@pytest.mark.parametrize("provider", ["openai", "anthropic", "gemini", "langgraph"])
def test_doctor_is_offline_and_disposable(provider, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    result = diagnose(provider)
    assert result["ok"], result
    assert result["simulated"] and not result["provider_contacted"]
    assert not (tmp_path / ".agentshield").exists()


def test_doctor_json(capsys, monkeypatch):
    monkeypatch.setattr("sys.argv", ["doctor", "--integration", "openai"])
    main()
    assert json.loads(capsys.readouterr().out)["ok"]


def test_langgraph_diagnostic_does_not_inherit_enabled_trace(monkeypatch, tmp_path):
    import requests
    from langchain_core.tracers.langchain import wait_for_all_tracers
    from langsmith import Client, tracing_context

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_ENDPOINT", "https://trace.example.test")
    monkeypatch.setenv("LANGSMITH_API_KEY", "synthetic-test-only")
    requests_seen = []

    def intercepted(self, request, **kwargs):
        requests_seen.append((request.method, request.url))
        response = requests.Response()
        response.status_code = 200
        response.url = request.url
        response.request = request
        response._content = b"{}"
        response.headers["Content-Type"] = "application/json"
        return response

    # All requests are intercepted; this test never contacts a provider.
    monkeypatch.setattr(requests.sessions.Session, "send", intercepted)
    client = Client(
        api_url="https://trace.example.test",
        api_key="synthetic-test-only",
        auto_batch_tracing=False,
        info={},
    )
    with tracing_context(enabled=True, client=client):
        # Positive control: the normal example inherits tracing, so the mocked
        # transport must actually see telemetry before testing the diagnostic.
        from agentshield.example import main as example

        example()
        wait_for_all_tracers()
        assert any(method in {"POST", "PATCH"} for method, _ in requests_seen)
        requests_seen.clear()
        result = diagnose("langgraph")
        wait_for_all_tracers()
        # The nested diagnostic must not turn off tracing for the caller.
        from langsmith import get_tracing_context

        assert get_tracing_context()["enabled"] is True
    assert result["ok"] and result["provider_contacted"] is False
    assert requests_seen == []
