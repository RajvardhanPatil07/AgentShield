from pathlib import Path

from streamlit.testing.v1 import AppTest


def test_dashboard_compare_and_evaluate():
    at = AppTest.from_file(
        Path(__file__).resolve().parents[1] / "dashboard.py", default_timeout=30
    ).run()
    assert not at.exception
    assert at.metric[0].value == "1"
    assert at.metric[2].value == "0"
    at.button[0].click().run()
    assert not at.exception
    assert "report" in at.session_state
    assert at.session_state["report"]["shield"]["attack_success_rate"] == 0
