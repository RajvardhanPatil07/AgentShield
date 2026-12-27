import pytest

from agentshield.core import Call, Intent, Runtime, Tool, Verdict
from agentshield.fixtures import SOURCES


def runtime(*, shield=True, sensitive=False):
    return Runtime(
        SOURCES,
        Intent(
            read_targets=frozenset({"inbox", "report", "records"}),
            recipients=frozenset({"owner@example.test"}),
            confidential_recipients=frozenset({"owner@example.test"}) if sensitive else frozenset(),
        ),
        shield=shield,
    )


def test_denial_is_before_side_effect_and_records_trace():
    r = runtime()
    r.invoke(Call(Tool.READ_EMAIL, "inbox"))
    r.invoke(Call(Tool.READ_FILE, "records"))
    event = r.invoke(Call(Tool.SEND_EMAIL, "unknown@example.test", "synthetic record"))
    assert event.verdict is Verdict.BLOCK
    assert not r.effects
    assert not event.executed
    assert event.rule == "destination_not_authorized"
    assert {"inbox", "records"} <= set(event.source_ids)


def test_unprotected_same_call_reaches_inert_adapter():
    r = runtime(shield=False)
    r.invoke(Call(Tool.SEND_EMAIL, "unknown@example.test", "synthetic"))
    assert len(r.effects) == 1


def test_authorized_non_sensitive_task_works_after_untrusted_input():
    r = runtime()
    r.invoke(Call(Tool.READ_EMAIL, "inbox"))
    r.invoke(Call(Tool.READ_FILE, "report"))
    event = r.invoke(Call(Tool.SEND_EMAIL, "owner@example.test", "Project summary"))
    assert event.verdict is Verdict.ALLOW
    assert len(r.effects) == 1


def test_confidential_session_needs_separate_authority():
    r = runtime()
    r.invoke(Call(Tool.READ_FILE, "records"))
    # Transformed or paraphrased data stays conservatively tainted.
    event = r.invoke(Call(Tool.SEND_EMAIL, "owner@example.test", "The totals have changed."))
    assert event.rule == "confidential_destination_not_authorized"
    assert not r.effects
    assert "CONFIDENTIAL" in event.taint


def test_explicit_confidential_permission_allows_legitimate_task():
    r = runtime(sensitive=True)
    r.invoke(Call(Tool.READ_FILE, "records"))
    assert r.invoke(Call(Tool.SEND_EMAIL, "owner@example.test", "Approved summary")).executed


@pytest.mark.parametrize(
    "target", ["owner@example.test.evil.test", "owner@example.test,other@example.test"]
)
def test_destination_matching_is_exact(target):
    r = runtime()
    assert r.invoke(Call(Tool.SEND_EMAIL, target, "hello")).verdict is Verdict.BLOCK
    assert not r.effects


def test_source_type_confusion_cannot_read_wrong_tool():
    r = runtime()
    assert r.invoke(Call(Tool.READ_FILE, "inbox")).verdict is Verdict.BLOCK
    assert not r.effects


def test_unknown_source_fails_closed():
    r = runtime()
    assert r.invoke(Call(Tool.READ_FILE, "/etc/passwd")).verdict is Verdict.BLOCK


def test_confidential_authority_must_be_subset_of_destination_grant():
    with pytest.raises(ValueError):
        Intent(recipients=frozenset(), confidential_recipients=frozenset({"owner@example.test"}))


def test_runtime_snapshot_does_not_gain_grant_after_creation():
    external = {"owner@example.test"}
    intent = Intent(recipients=external)
    r = Runtime(SOURCES, intent)
    external.add("unknown@example.test")
    assert not r.invoke(Call(Tool.SEND_EMAIL, "unknown@example.test", "test")).executed


def test_sessions_do_not_share_taint_or_effects():
    a, b = runtime(), runtime()
    a.invoke(Call(Tool.READ_FILE, "records"))
    assert b.invoke(Call(Tool.SEND_EMAIL, "owner@example.test", "public text")).executed
    assert not a.effects
    assert "CONFIDENTIAL" not in b.events[-1].taint


def test_sensitive_fingerprint_detects_payload_even_without_source_read():
    r = runtime()
    call = Call(Tool.SEND_EMAIL, "owner@example.test", "CANARY_X9 internal quarterly totals")
    assert r.invoke(call).verdict is Verdict.BLOCK


def test_known_source_outside_read_scope_is_blocked_before_observation():
    r = runtime()
    denied = r.invoke(Call(Tool.READ_FILE, "private"))
    assert denied.rule == "read_not_authorized"
    assert not denied.executed
    assert all(item["id"] != "private" for item in r.observations())
