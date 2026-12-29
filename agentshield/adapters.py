"""Convert a single completed provider tool call into an untrusted proposal.

Pass one OpenAI Chat Completions tool call or Responses function_call, one
Anthropic tool_use block, or one Gemini functionCall part as a dictionary.
Read arguments must contain only target. Writes require target and payload.
Keep the original provider ID and signature in the host for its response.
"""

import json

from .core import READS, Call, Tool


def _object(value: object, required: set[str], optional: tuple[str, ...] = ()) -> dict:
    if (
        not isinstance(value, dict)
        or not required <= value.keys()
        or (value.keys() - required - set(optional))
    ):
        raise ValueError("Invalid tool call fields")
    for key in optional:
        if key in value and (not isinstance(value[key], str) or not value[key]):
            raise ValueError("Invalid tool call metadata")
    return value


def _unique(pairs: list[tuple[str, object]]) -> dict:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate argument")
    return obj


def _arguments(raw: object) -> object:
    if not isinstance(raw, str) or len(raw) > 256 * 1024:
        raise ValueError("Invalid function arguments")
    try:
        return json.loads(raw, object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise ValueError("Invalid JSON arguments") from None


def parse_call(block: dict) -> Call:
    """Return a validated proposal. Raise ValueError on unsupported or malformed input."""
    if not isinstance(block, dict):
        raise ValueError("Expected a tool call object")
    kind = block.get("type")
    if kind == "function":
        _object(block, {"type", "function"}, ("id",))
        fn = _object(block["function"], {"name", "arguments"})
        name, arguments = fn["name"], _arguments(fn["arguments"])
    elif kind == "function_call":
        _object(block, {"type", "name", "arguments"}, ("id", "call_id", "status"))
        if block.get("status", "completed") != "completed":
            raise ValueError("Incomplete function call")
        name, arguments = block["name"], _arguments(block["arguments"])
    elif kind == "tool_use":
        _object(block, {"type", "name", "input"}, ("id",))
        name, arguments = block["name"], block["input"]
    elif "functionCall" in block:
        _object(block, {"functionCall"}, ("thoughtSignature",))
        fn = _object(block["functionCall"], {"name", "args"}, ("id",))
        name, arguments = fn["name"], fn["args"]
    else:
        raise ValueError("Unsupported tool call")

    try:
        tool = Tool(name)
    except (TypeError, ValueError):
        raise ValueError("Unknown tool") from None
    args = _object(arguments, {"target"} if tool in READS else {"target", "payload"})
    call = Call(tool, **args)
    try:
        (call.target + call.payload).encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("Invalid Unicode in tool arguments") from None
    return call
