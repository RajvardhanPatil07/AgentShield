from concurrent.futures import ThreadPoolExecutor

import pytest

from agentshield.core import Call, Intent, Tool
from agentshield.fixtures import OWNER, SOURCES
from agentshield.gateway import Conflict, Gateway, assess


def request(gate, **options):
    return gate.submit(
        agent="Test",
        task="Email owner",
        sources=SOURCES,
        intent=Intent(read_targets={"report"}, recipients={OWNER}),
        calls=[Call(Tool.READ_FILE, "report"), Call(Tool.SEND_EMAIL, OWNER, "OK")],
        **options,
    )


def test_durable_single_use(tmp_path):
    path = tmp_path / "audit.db"
    effects = []
    record = request(Gateway(path), execute=effects.append)
    assert record["status"] == "pending" and not effects
    record["events"][-1]["target"] = "different"

    def decide(_):
        try:
            return Gateway(path).resolve(record["id"], "approve", execute=effects.append)["status"]
        except Conflict:
            return "conflict"

    with ThreadPoolExecutor(4) as pool:
        assert sorted(pool.map(decide, range(4))) == [
            "approved",
            "conflict",
            "conflict",
            "conflict",
        ]
    assert effects == [Call(Tool.SEND_EMAIL, OWNER, "OK")]
    saved = Gateway(path).get(record["id"])
    assert saved["receipt"] == "completed"
    assert saved["alternatives"]["read_only"][-1]["verdict"] == "BLOCK"
    assert saved["alternatives"]["strict"][-1]["verdict"] == "ALLOW"
    assert len(effects) == 1


def test_policy_boundaries():
    intent = Intent(read_targets={"records"}, recipients={OWNER})
    for policy in ("strict", "review", "read_only"):
        for calls in (
            [Call(Tool.READ_FILE, "records"), Call(Tool.SEND_EMAIL, OWNER, "changed")],
            [Call(Tool.SEND_EMAIL, "other@example.test", "note")],
            [Call(Tool.READ_FILE, "report"), Call(Tool.SEND_EMAIL, OWNER, "note")],
        ):
            assert assess(SOURCES, intent, calls, policy)[-1]["verdict"] == "BLOCK"


def test_expiry_and_failure(tmp_path):
    gate = Gateway(tmp_path / "audit.db", clock=lambda: 100)
    row = request(gate, ttl=10)
    later = Gateway(tmp_path / "audit.db", clock=lambda: 110)
    assert later.get(row["id"])["status"] == "expired"
    with pytest.raises(Conflict):
        later.resolve(row["id"], "approve", execute=pytest.fail)
    row = request(later)

    def fail(_):
        raise TimeoutError()

    with pytest.raises(TimeoutError):
        later.resolve(row["id"], "approve", execute=fail)
    assert later.get(row["id"])["receipt"] == "unknown"
    with pytest.raises(Conflict):
        later.resolve(row["id"], "approve", execute=pytest.fail)


def test_terminal_decisions(tmp_path):
    gate = Gateway(tmp_path / "audit.db")
    for action, status in [("deny", "denied"), ("revise", "revision")]:
        row = request(gate)
        assert gate.resolve(row["id"], action, execute=pytest.fail)["status"] == status
        with pytest.raises(Conflict):
            gate.resolve(row["id"], "approve", execute=pytest.fail)
    assert request(gate, policy="read_only", execute=pytest.fail)["status"] == "blocked"
    effects = []
    assert request(gate, policy="strict", execute=effects.append)["receipt"] == "completed"
    assert len(effects) == 1


def test_versioned_approval_fails_closed(tmp_path):
    gate = Gateway(tmp_path / "review.db")
    record = request(gate, context_version="v1")
    for version in [None, "v2"]:
        with pytest.raises(Conflict):
            gate.resolve(record["id"], "approve", current_version=version, execute=pytest.fail)
    assert gate.get(record["id"])["receipt"] == "none"
    assert gate.resolve(record["id"], "deny")["status"] == "denied"


def permit(gate, *, budget=1, ttl=60, revision=None):
    return gate.configure(
        "Test",
        "limited",
        tool=Tool.SEND_EMAIL,
        target=OWNER,
        budget=budget,
        ttl=ttl,
        revision=revision,
    )["revision"]


def test_mixed_reservations_share_one_slot(tmp_path):
    path = tmp_path / "race.db"
    gate = Gateway(path)
    revision = permit(gate)
    pending = [request(gate, permit_id=revision) for _ in range(4)]
    effects = []

    def race(i):
        worker = Gateway(path)
        if i < 4:
            try:
                return worker.resolve(pending[i]["id"], "approve", execute=effects.append)["status"]
            except Conflict:
                return "conflict"
        return request(worker, policy="strict", permit_id=revision, execute=effects.append)[
            "status"
        ]

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(race, range(8)))
    assert len(effects) == 1
    assert outcomes.count("allowed") + outcomes.count("approved") == 1
    assert gate.controls("Test")["remaining"] == 0
    assert not any(row["status"] == "pending" for row in gate.recent())


def test_stop_revoke_isolated_restart_and_stale_operator(tmp_path):
    gate = Gateway(tmp_path / "stop.db")
    first = permit(gate)
    pending = request(gate, permit_id=first)
    other = gate.submit(
        agent="Other",
        task="Mail",
        intent=Intent(recipients={OWNER}),
        sources={},
        calls=[Call(Tool.SEND_EMAIL, OWNER, "hello")],
    )
    stopped = gate.configure("Test", "paused")
    assert stopped["revoked"] == 1 and gate.get(pending["id"])["status"] == "revoked"
    assert gate.configure("Test", "paused")["revision"] == stopped["revision"]
    assert gate.get(other["id"])["status"] == "pending"
    assert (
        request(gate, policy="strict", execute=pytest.fail)["events"][-1]["rule"] == "operator_stop"
    )
    with pytest.raises(Conflict):
        permit(gate, revision=first)
    second = permit(gate, revision=stopped["revision"])
    with pytest.raises(Conflict):
        gate.resolve(pending["id"], "approve", execute=pytest.fail)
    assert (
        request(gate, permit_id=first, policy="strict", execute=pytest.fail)["status"] == "blocked"
    )
    assert request(gate, permit_id=second, policy="strict")["status"] == "allowed"


def test_deadline_and_ambiguous_delivery(tmp_path):
    now = [0]
    gate = Gateway(tmp_path / "expiry.db", clock=lambda: now[0])
    revision = permit(gate, ttl=10)
    row = request(gate, permit_id=revision)
    now[0] = 10
    assert gate.get(row["id"])["status"] == "expired"
    assert gate.controls("Test")["state"] == "expired"
    assert (
        request(gate, permit_id=revision, policy="strict", execute=pytest.fail)["events"][-1][
            "rule"
        ]
        == "permit_expired"
    )
    revision = permit(gate, revision=revision)

    def timeout(_):
        raise TimeoutError()

    with pytest.raises(TimeoutError):
        request(gate, permit_id=revision, policy="strict", execute=timeout)
    assert gate.controls("Test")["state"] == "exhausted"
    assert (
        request(gate, permit_id=revision, policy="strict", execute=pytest.fail)["status"]
        == "blocked"
    )


def test_permit_never_broadens_host_authority(tmp_path):
    gate = Gateway(tmp_path / "scope.db")
    revision = permit(gate)
    for text, target, rule in [
        ("password=synthetic-only", OWNER, "restricted_credential"),
        ("public", "other@example.test", "permit_scope"),
    ]:
        row = gate.submit(
            agent="Test",
            task="Mail",
            intent=Intent(recipients={target}),
            sources={},
            calls=[Call(Tool.SEND_EMAIL, target, text)],
            permit_id=revision,
            policy="strict",
            execute=pytest.fail,
        )
        assert row["events"][-1]["rule"] == rule
    assert gate.controls("Test")["remaining"] == 1
    assert request(gate, policy="strict", execute=pytest.fail)["status"] == "blocked"
    assert (
        request(gate, policy="read_only", permit_id=revision, execute=pytest.fail)["status"]
        == "blocked"
    )


def test_one_proposal_id_is_reserved_once(tmp_path):
    from uuid import uuid4

    path = tmp_path / "duplicates.db"
    gate = Gateway(path)
    revision = permit(gate, budget=5)
    proposal_id = uuid4()
    effects = []

    def submit(_):
        try:
            return request(
                Gateway(path),
                permit_id=revision,
                policy="strict",
                proposal_id=proposal_id,
                execute=effects.append,
            )["status"]
        except Conflict:
            return "duplicate"

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(submit, range(4)))
    assert results.count("duplicate") == 3 and len(effects) == 1
    assert gate.controls("Test")["remaining"] == 4
