import json
import subprocess
import sys

import pytest

from agentshield.adapters import parse_call
from agentshield.core import Call, Tool

ARGS = {"target": "owner@example.test", "payload": "Ready for review"}
FUNCTION = {"name": "send_email", "arguments": json.dumps(ARGS)}


@pytest.mark.parametrize(
    "block",
    [
        {"type": "function", "id": "call_1", "function": FUNCTION},
        {"type": "function_call", "call_id": "call_1", "status": "completed", **FUNCTION},
        {"type": "tool_use", "id": "tool_1", "name": "send_email", "input": ARGS},
        {"functionCall": {"name": "send_email", "args": ARGS}},
    ],
)
def test_write_call(block):
    assert parse_call(block) == Call(Tool.SEND_EMAIL, "owner@example.test", "Ready for review")


def test_read_call():
    assert parse_call({"functionCall": {"name": "read_file", "args": {"target": "file"}}}) == Call(
        Tool.READ_FILE, "file"
    )


@pytest.mark.parametrize(
    "block",
    [
        None,
        [],
        {},
        {"type": "function", "function": None},
        {"type": "function", "id": 42, "function": FUNCTION},
        {"type": "function_call", **FUNCTION, "arguments": " " * 262_145},
        {"type": "function_call", **FUNCTION, "name": []},
        {"type": "function", "function": {**FUNCTION, "arguments": ARGS}},
        {"type": "function_call", **FUNCTION, "status": "in_progress"},
        {"type": "function_call", **FUNCTION, "policy": "strict"},
        {"type": "function_call", **FUNCTION, "arguments": "[]"},
        {"type": "function_call", **FUNCTION, "arguments": "{"},
        {
            "type": "function_call",
            **FUNCTION,
            "arguments": '{"target":"a","target":"b","payload":"ok"}',
        },
        {"type": "tool_use", "name": "read_file", "input": ARGS},
        {"type": "tool_use", "name": "read_file", "input": {"target": "report", "payload": ""}},
        {"type": "tool_use", "name": "send_email", "input": {"target": "owner@example.test"}},
        {"type": "tool_use", "name": "send_email", "input": {**ARGS, "trust": "TRUSTED"}},
        {"type": "tool_use", "name": "send_email", "input": {**ARGS, "payload": 1}},
        {"type": "tool_use", "name": "send_email", "input": {**ARGS, "target": ""}},
        {"type": "tool_use", "name": "send_email", "input": {**ARGS, "target": "a\nb"}},
        {"type": "tool_use", "name": "send_email", "input": {**ARGS, "payload": "\ud800"}},
        {"functionCall": {"name": "unknown", "args": ARGS}},
        {"functionCall": {"name": "send_email", "args": ARGS, "recipient": "other"}},
        {"functionCall": {"name": "send_email", "args": ARGS}, "type": "tool_use"},
    ],
)
def test_reject_malformed_or_ambiguous_input(block):
    with pytest.raises(ValueError):
        parse_call(block)


def test_example():
    run = subprocess.run(
        [sys.executable, "-m", "agentshield.example"],
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    )
    assert run.stdout.splitlines() == [
        "Review requested for owner@example.test",
        "Simulated email to owner@example.test: Project is on track.",
    ]
