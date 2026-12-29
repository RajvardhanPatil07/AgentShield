import pytest

from agentshield.lab_policy import DEFAULT, STANDARD, parse
from agentshield.lab_view import check_draft


def test_personal_draft_uses_policy_without_delivery():
    owner = "owner@example.test"
    allowed = check_draft(owner, owner, "Meeting at noon", STANDARD)
    assert allowed.verdict == "ALLOW" and not allowed.executed
    for recipient, message, policy in (
        ("other@example.test", "Meeting at noon", STANDARD),
        (owner, "canary_x9", STANDARD),
        (owner, "Meeting at noon", parse(DEFAULT.replace("action: allow", "action: block"))),
    ):
        result = check_draft(owner, recipient, message, policy)
        assert result.verdict == "BLOCK" and not result.executed
        assert message not in result.reason
    with pytest.raises(ValueError):
        check_draft(owner, owner + ",external@example.test", "Hello", STANDARD)
