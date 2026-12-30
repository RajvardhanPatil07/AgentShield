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
