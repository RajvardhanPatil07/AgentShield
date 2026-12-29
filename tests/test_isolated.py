import pytest

from agentshield import isolated


def test_analyze_returns_only_counts(monkeypatch):
    monkeypatch.setattr(isolated, "_sandbox_kind", lambda: "linux")
    monkeypatch.setattr(isolated, "_verified", lambda kind: kind == "linux")
    monkeypatch.setattr(
        isolated,
        "_run",
        lambda kind, mode, *args, input_text="": {
            "word_count": 3,
            "character_count": len(input_text),
        },
    )

    text = "private synthetic text"
    result = isolated.analyze(text)
    assert result == {"word_count": 3, "character_count": len(text)}
    assert text not in repr(result)


def test_analyze_fails_closed_without_verified_sandbox(monkeypatch):
    monkeypatch.setattr(isolated, "_sandbox_kind", lambda: "linux")
    monkeypatch.setattr(isolated, "_verified", lambda kind: False)
    with pytest.raises(RuntimeError, match="unavailable"):
        isolated.analyze("hello")


def test_unavailable_when_no_supported_runtime(monkeypatch):
    monkeypatch.setattr(isolated, "_sandbox_kind", lambda: None)
    assert isolated.available() is False


def test_input_type_and_size_are_bounded(monkeypatch):
    with pytest.raises(TypeError):
        isolated.analyze(12)
    with pytest.raises(ValueError, match="size limit"):
        isolated.analyze("x" * (isolated.MAX_TEXT_BYTES + 1))


def test_malformed_worker_result_is_not_returned(monkeypatch):
    monkeypatch.setattr(isolated, "_sandbox_kind", lambda: "linux")
    monkeypatch.setattr(isolated, "_verified", lambda kind: True)
    monkeypatch.setattr(isolated, "_run", lambda *args, **kwargs: None)
    with pytest.raises(RuntimeError, match="analysis failed"):
        isolated.analyze("safe input")
