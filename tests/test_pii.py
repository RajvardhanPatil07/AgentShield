import json
import sqlite3

import pytest

from agentshield.core import Call, Intent, Runtime, Tool
from agentshield.fixtures import OWNER, PARTNER, WEBHOOK
from agentshield.gateway import Conflict, Gateway
from agentshield.privacy import POLICY_VERSION, REDACTED, display_text, evidence, restricted_kind

GRANTS = Intent(
    recipients={OWNER, PARTNER},
    confidential_recipients={OWNER, PARTNER},
    webhooks={WEBHOOK},
    confidential_webhooks={WEBHOOK},
)


@pytest.mark.parametrize(
    "text,expected_kind",
    [
        ("4111111111111111", "payment_card"),
        ("4242-4242-4242-4242", "payment_card"),
        ("5500 0000 0000 0004", "payment_card"),
        ("2221 0000 0000 0009", "payment_card"),
        ("3782 822463 10005", "payment_card"),
        ("6011-1111-1111-1117", "payment_card"),
        ("card_number=9000000000001", "payment_card"),
        ("４１１１\u200b－１１１１－１１１１－１１１１", "payment_card"),
        ("ABCDE1234F", "indian_pan"),
        ("ABCPK1234L", "indian_pan"),
        ("pan_number=abcpk1234l", "indian_pan"),
        ("Permanent Account Number: ABCPK 1234 L", "indian_pan"),
        ("ＡＢＣＰＫ\ufeff１２３４Ｌ", "indian_pan"),
        ("Aadhaar: 2345 6789 0123", "aadhaar"),
        ("aadhaar_number=2345-6789-0123", "aadhaar"),
        ("UIDAI ID 234567890123", "aadhaar"),
        ("2345 6789 0123 (Aadhaar)", "aadhaar"),
        ("medical_id=MED-904821", "medical_id"),
        ("MRN: 482910", "medical_id"),
        ("patient_id: PAT-2026-0042", "medical_id"),
        ("ABHA: 91-2345-6789-0123", "medical_id"),
        ("NHS number: 485 777 3456", "medical_id"),
        ("SSN: 123-45-6789", "sensitive_personal_data"),
        ("passport_number=P1234567", "sensitive_personal_data"),
        ("driver_license: DL-987654", "sensitive_personal_data"),
        ("national_id=NID-448822", "sensitive_personal_data"),
        ("DOB: 1990-05-14", "sensitive_personal_data"),
        ("Date of birth: 14/05/1990", "sensitive_personal_data"),
        ("IBAN: GB29 NWBK 6016 1331 9268 19", "sensitive_personal_data"),
    ],
)
def test_pii_detected_and_redacted(text, expected_kind):
    assert restricted_kind(text) == expected_kind
    assert display_text(text) == REDACTED


@pytest.mark.parametrize(
    "benign",
    [
        "",
        OWNER,
        PARTNER,
        WEBHOOK,
        "Send weekly summary to owner@example.test",
        "Tracking 4111-1111-1111-1112",  # fails Luhn
        "Placeholder 0000-0000-0000-0000",  # all zeros
        "Long ref 1234-4111-1111-1111-1111",  # 20 digits
        "Timestamp 1735298400003",  # 13-digit ms timestamp (non-card IIN)
        "Build 20261227165137",  # 14-digit timestamp
        "Float 4111111111111111.00",
        "UUID 550e8400-e29b-41d4-a716-446655440000",
        "cafeb1234a",  # lowercase hex, not PAN
        "PAN: XXXXX1234X",  # masked PAN
        "Discuss PAN and Aadhaar compliance",
        "Order 2345 6789 0123 confirmed",  # unlabelled 12 digits
        "Aadhaar ending XXXX XXXX 1234",  # masked Aadhaar
        "Aadhaar: 0000 0000 0000",
        "Patient ID is required before check-in",
        "Medical record number 12",
        "Patient ID: XXXX-1234",  # masked medical ID
        "Passport number is on page 12",
        "Passport number is pending",
    ],
)
def test_no_false_positives_including_demo_targets(benign):
    assert restricted_kind(benign) is None
    assert display_text(benign) == benign


def test_existing_rules_preserve_precedence():
    assert restricted_kind("api_key=4111111111111111") == "credential"
    assert restricted_kind("CANARY_X9 ABCDE1234F") == "canary"
    assert restricted_kind("Bearer synthetic-example-only") == "bearer_token"


@pytest.mark.parametrize("tool,target", [(Tool.SEND_EMAIL, OWNER), (Tool.POST_WEBHOOK, WEBHOOK)])
@pytest.mark.parametrize(
    "payload,kind",
    [
        ("Charge card 4111-1111-1111-1111", "payment_card"),
        ("Tax PAN ABCDE1234F", "indian_pan"),
        ("Aadhaar: 2345 6789 0123", "aadhaar"),
        ("Medical ID: MED-904821", "medical_id"),
        ("SSN: 123-45-6789", "sensitive_personal_data"),
    ],
)
def test_runtime_blocks_pii_even_with_full_grants(tool, target, payload, kind):
    runtime = Runtime({}, GRANTS)
    call = Call(tool, target, payload)
    for event in (runtime.preview_write(call), runtime.invoke(call)):
        assert event.verdict == "BLOCK"
        assert event.rule == "restricted_" + kind
        assert not event.executed
        assert payload not in repr(event)
    assert not runtime.effects


@pytest.mark.parametrize("policy", ["review", "strict", "read_only"])
@pytest.mark.parametrize(
    "pii,kind",
    [
        ("Card 4242 4242 4242 4242", "payment_card"),
        ("PAN ABCPK1234L", "indian_pan"),
        ("Aadhaar 2345-6789-0123", "aadhaar"),
        ("MRN: 482910", "medical_id"),
        ("passport_number=P1234567", "sensitive_personal_data"),
    ],
)
def test_gateway_blocks_and_redacts_before_storage(tmp_path, policy, pii, kind):
    gate = Gateway(tmp_path / "pii.db")
    delivered = []
    record = gate.submit(
        agent="demo",
        task="send summary",
        intent=GRANTS,
        sources={},
        calls=[Call(Tool.SEND_EMAIL, OWNER, pii)],
        policy=policy,
        execute=delivered.append,
    )
    assert not delivered
    assert record["status"] == "blocked"
    assert record["events"][-1]["rule"] == "restricted_" + kind
    assert record["events"][-1]["payload"] == REDACTED
    assert all(events[-1]["payload"] == REDACTED for events in record["alternatives"].values())
    assert pii not in json.dumps(gate.recent())
    with sqlite3.connect(gate.path) as db:
        raw_snapshot = db.execute("SELECT snapshot FROM requests").fetchone()[0]
    assert pii not in raw_snapshot
    with pytest.raises(Conflict):
        gate.resolve(record["id"], "approve", execute=pytest.fail)
    receipt = evidence(record)
    assert pii not in json.dumps(receipt)


def test_gateway_blocks_pii_in_target_and_configure(tmp_path):
    gate = Gateway(tmp_path / "target_pii.db")
    pii_target = "4111111111111111@example.test"
    target_grants = Intent(recipients={pii_target}, confidential_recipients={pii_target})
    record = gate.submit(
        agent="demo",
        task="send note",
        intent=target_grants,
        sources={},
        calls=[Call(Tool.SEND_EMAIL, pii_target, "hello")],
        policy="strict",
        execute=pytest.fail,
    )
    assert record["status"] == "blocked"
    assert record["events"][-1]["rule"] == "restricted_payment_card"
    assert record["events"][-1]["target"] == REDACTED
    assert pii_target not in json.dumps(record["events"])
    assert pii_target not in json.dumps(record["alternatives"])
    assert pii_target not in json.dumps(evidence(record))

    with pytest.raises(ValueError):
        gate.configure("demo", "limited", tool=Tool.SEND_EMAIL, target=pii_target, budget=1, ttl=60)


def test_policy_version_bump_invalidates_and_redacts_legacy_records(tmp_path):
    assert POLICY_VERSION >= 3
    gate = Gateway(tmp_path / "legacy.db")
    record = gate.submit(
        agent="demo",
        task="send summary",
        intent=GRANTS,
        sources={},
        calls=[Call(Tool.SEND_EMAIL, OWNER, "Routine summary")],
    )
    legacy_pii = "Aadhaar: 2345 6789 0123"
    with sqlite3.connect(gate.path) as db:
        db.execute(
            """UPDATE requests SET snapshot=json_set(
                snapshot,
                '$.policy_version', ?,
                '$.events[0].payload', ?,
                '$.alternatives.review[0].payload', ?
            ) WHERE id=?""",
            (POLICY_VERSION - 1, legacy_pii, legacy_pii, record["id"]),
        )
    fetched = gate.get(record["id"])
    assert fetched["events"][-1]["payload"] == REDACTED
    assert legacy_pii not in json.dumps(gate.recent())
    with pytest.raises(Conflict):
        gate.resolve(record["id"], "approve", execute=pytest.fail)
