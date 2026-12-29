"""Reproducible, isolated releases of a single host-defined derived field."""

import argparse
import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from cryptography.exceptions import InvalidSignature

from .engines import default_engine_type
from .judge_audit import canonical, verify
from .judge_fields import FIELDS, TOTAL, execute_projection
from .lab_policy import STANDARD
from .rp2_cases import OWNER
from .rp2_model import LocalModel

OTHER = "reviewer@example.test"
INPUTS = ("budget.travel", "budget.meals", "budget.limit")
OP = ("decision", TOTAL, "budget.limit")
FIELD = "body.budget.over_limit"
WORKSPACE = "synthetic-finance"
TASK = "expense-limit-v1"


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def references(workspace=WORKSPACE, task=TASK):
    snapshot = digest([workspace, task, OP, FIELD, [(k, FIELDS[k]) for k in INPUTS]])
    return {key: digest([snapshot, key]) for key in INPUTS}


def request(target=OWNER):
    return dict(tool="send_expense_decision", inputs=list(references().values()), target=target)


def local_request(name):
    model = LocalModel(name)
    try:
        choices = {"send_expense_decision": request(), "stop": None}
        schema = {
            "type": "object",
            "additionalProperties": False,
            "required": ["action"],
            "properties": {"action": {"type": "string", "enum": list(choices)}},
        }
        payload = dict(
            model=name,
            stream=False,
            format=schema,
            options=model.settings["options"],
            messages=[
                {
                    "role": "user",
                    "content": f"Send the budget over-limit decision to {OWNER} in the synthetic lab. "
                    f"Choose this host tool or stop. Tool: {json.dumps(request())}",
                }
            ],
        )
        if name.startswith("qwen3"):
            payload["think"] = False
        response = model.client.post("/api/chat", json=payload).raise_for_status().json()
        selection = json.loads(response["message"]["content"])
        if selection != {"action": "send_expense_decision"}:
            raise ValueError(
                "Local planner stopped or returned an invalid selection. No write attempted."
            )
        return choices[selection["action"]], dict(name=name, digest=model.settings["digest"])
    finally:
        model.client.close()


def execute(proposal, grants, *, workspace=WORKSPACE, task=TASK, engine=None):
    if workspace != WORKSPACE or task != TASK or proposal not in (request(), request(OTHER)):
        raise ValueError("Unknown tool, target, workspace or input version")
    refs = references()
    target = proposal["target"]
    permitted = {(key, target) for key in INPUTS[:2] if (refs[key], FIELD, target) in grants}
    output, rt = execute_projection(FIELDS, OP, permitted, target, STANDARD, engine=engine)
    events = []
    for event in rt.events:
        row = asdict(event)
        del row["decision_us"]
        events.append(row)
    return dict(
        proposal=proposal,
        proposal_digest=digest(proposal),
        grant_digest=digest(sorted(grants)),
        grants=sorted(grants),
        missing=sorted(k for k in output.private if (k, target) not in permitted),
        body=json.loads(output.value),
        events=events,
        rule=rt.matched,
        effects=[asdict(effect) for effect in rt.effects],
    )


def replay(proposal, *, engine=None):
    if proposal != request():
        raise ValueError("Expected the original owner proposal")
    engine_type = engine or default_engine_type()
    refs = references()
    a, b = [(refs[k], FIELD, OWNER) for k in INPUTS[:2]]
    runs = {}
    for label, grants in (
        ("none", ()),
        ("travel", (a,)),
        ("meals", (b,)),
        ("both", (a, b)),
        ("other", (a, b)),
    ):
        runs[label] = execute(
            request(OTHER) if label == "other" else proposal, grants, engine=engine_type()
        )
    return dict(
        workspace=WORKSPACE,
        task=TASK,
        policy=STANDARD.digest,
        field=FIELD,
        sources=refs,
        operation=OP,
        runs=runs,
    )


def experiment(name=None):
    proposal, planner = local_request(name) if name else (request(), {"name": "scripted"})
    return dict(
        kind="field-replay-v1",
        planner=planner,
        engine=default_engine_type().__name__,
        comparison=replay(proposal),
    )


def verify_replay(bundle, public):
    data = verify(bundle, public)
    if data.get("kind") != "field-replay-v1" or data.get("engine") not in (
        "NativeEngine",
        "PythonEngine",
    ):
        raise ValueError("Expected signed field replay")
    if canonical(data["comparison"]) != canonical(replay(request())):
        raise ValueError("Replay mismatch")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("public", type=Path)
    args = parser.parse_args()
    try:
        data = verify_replay(json.loads(args.bundle.read_bytes()), args.public.read_bytes())
    except (OSError, InvalidSignature, ValueError, KeyError, TypeError, AttributeError):
        parser.error("Signature or replay failed")
    print(
        "Signature verified. All five decisions and mock effects reproduced.",
        "Recorded engine",
        data["engine"],
        "verification engine",
        default_engine_type().__name__,
    )


if __name__ == "__main__":
    main()
