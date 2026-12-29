from subprocess import CalledProcessError

import pytest

from agentshield.sandbox import start


def test_setup_reuses_dependencies_until_requirements_change(tmp_path, monkeypatch):
    environment = tmp_path / ".agentshield-venv"
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("dependency==1\n", encoding="utf-8")
    commands = []

    def run(command, *, check):
        commands.append(command)
        if "pip" in command:
            python = environment / ("Scripts/python.exe" if start.os.name == "nt" else "bin/python")
            python.parent.mkdir(exist_ok=True)
            python.touch()

    monkeypatch.setattr(start.subprocess, "run", run)

    python = start.prepare_environment(environment, requirements)
    assert python.is_file()
    assert start.prepare_environment(environment, requirements) == python
    assert len(commands) == 2
    assert commands[1][-2:] == ["--requirement", str(requirements)]

    requirements.write_text("dependency==2\n", encoding="utf-8")
    assert start.prepare_environment(environment, requirements) == python
    assert len(commands) == 4


def test_setup_retries_after_pip_error(tmp_path, monkeypatch):
    requirements = tmp_path / "requirements.txt"
    requirements.touch()
    environment = tmp_path / ".agentshield-venv"
    pip_attempts = []

    def run(command, *, check):
        if "pip" in command:
            pip_attempts.append(command)
            if len(pip_attempts) == 1:
                raise CalledProcessError(1, command)

    monkeypatch.setattr(start.subprocess, "run", run)

    with pytest.raises(RuntimeError, match="Check that Python includes venv and pip"):
        start.prepare_environment(environment, requirements)
    assert not (environment / ".requirements-sha256").exists()
    start.prepare_environment(environment, requirements)
    assert len(pip_attempts) == 2


def test_no_browser_still_prints_console_address(monkeypatch, capsys):
    opened = []
    monkeypatch.setattr(start.webbrowser, "open", opened.append)

    start.announce_ready("http://127.0.0.1:43210", no_browser=True)

    assert opened == []
    assert "AgentShield is ready at http://127.0.0.1:43210/#console" in capsys.readouterr().out
