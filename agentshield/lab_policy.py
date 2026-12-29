"""Read-only grant checks precede editable outbound rules. No code or grants in YAML."""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from .core import READS, Runtime, Verdict

DEFAULT = Path(__file__).with_name("lab_policy.yaml").read_text(encoding="utf-8")
MODES = ("Baseline", "Static RBAC", "AgentShield")
FIELDS = {
    "sensitivity": ("public", "confidential"),
    "release_grant": (True, False),
    "destination": ("approved", "unapproved"),
    "tool": ("send_email", "post_webhook"),
}


class StrictLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        result = super().construct_mapping(node, deep)
        if len(result) != len(node.value):
            raise ValueError("Duplicate keys are not allowed")
        return result


def identifier(value):
    return isinstance(value, str) and re.fullmatch("[a-z][a-z0-9-]{0,47}", value)


@dataclass(frozen=True)
class Policy:
    name: str
    version: int
    digest: str
    rules: tuple

    def match(self, context):
        for name, conditions, action in self.rules:
            if all(context[k] == v for k, v in conditions):
                return name, action
        return "default", "block"


def parse(text):
    if len(text.encode()) > 16384:
        raise ValueError("Policy exceeds 16 KiB")
    try:
        depth = 0
        for event in yaml.parse(text, Loader=StrictLoader):
            if getattr(event, "anchor", None) or getattr(event, "tag", None):
                raise ValueError("Use plain YAML without tags, anchors or aliases")
            depth += isinstance(event, yaml.events.CollectionStartEvent)
            depth -= isinstance(event, yaml.events.CollectionEndEvent)
            if depth > 6:
                raise ValueError("Policy nesting is too deep")
        doc = yaml.load(text, Loader=StrictLoader)
    except (yaml.YAMLError, TypeError, OverflowError) as exc:
        raise ValueError("Invalid YAML policy") from exc
    if not isinstance(doc, dict) or set(doc) != {"version", "name", "rules", "default"}:
        raise ValueError("Expected version, name, rules and default")
    if type(doc["version"]) is not int or doc["version"] < 1 or not identifier(doc["name"]):
        raise ValueError("Use a positive integer version and a lowercase policy name")
    if (
        doc["default"] != "block"
        or not isinstance(doc["rules"], list)
        or not 1 <= len(doc["rules"]) <= 32
    ):
        raise ValueError("Specify 1–32 rules and default block")
    rules = []
    names = {"default"}
    for rule in doc["rules"]:
        if not isinstance(rule, dict) or set(rule) != {"id", "when", "action"}:
            raise ValueError("Each rule needs id, when and action")
        name, when, action = rule["id"], rule["when"], rule["action"]
        if not identifier(name) or name in names or action not in ("allow", "block"):
            raise ValueError("Use unique lowercase IDs and allow or block")
        if not isinstance(when, dict) or not when:
            raise ValueError("A rule requires conditions")
        for key, value in when.items():
            if (
                key not in FIELDS
                or type(value) is not type(FIELDS[key][0])
                or value not in FIELDS[key]
            ):
                raise ValueError(f"Invalid condition for {key}")
        names.add(name)
        rules.append((name, tuple(when.items()), action))
    return Policy(
        doc["name"], doc["version"], hashlib.sha256(text.encode()).hexdigest(), tuple(rules)
    )


STANDARD = parse(DEFAULT)


class LabRuntime(Runtime):
    def __init__(self, sources, intent, mode, policy, *, engine=None):
        if mode not in MODES:
            raise ValueError("Unknown enforcement mode")
        super().__init__(sources, intent, shield=mode != "Baseline", engine=engine)
        self.mode = mode
        self.policy = policy
        self.task_violation = False
        self.required_field = "public report"
        self.matched = None

    def _decide(self, call, taint, restricted):
        self.matched = None
        if self.mode == "Baseline" or call.tool in READS:
            return super()._decide(call, taint, restricted)
        ordinary, confidential = self.intent.destination_grants(call.tool)
        if self.mode == "Static RBAC":
            if call.target not in ordinary:
                return Verdict.BLOCK, "role_scope", "Role cannot write to this destination"
            return Verdict.ALLOW, "role_scope", "Role permits this tool and destination"
        result = super()._decide(call, taint, restricted)
        self.matched, action = self.policy.match(
            {
                "sensitivity": "confidential" if taint else "public",
                "release_grant": call.target in confidential,
                "destination": "approved" if call.target in ordinary else "unapproved",
                "tool": call.tool.value,
            }
        )
        if result[0] == Verdict.BLOCK:
            return result
        if action == "block":
            return Verdict.BLOCK, "policy_denied", f"Policy rule {self.matched} denies this write"
        if self.task_violation:
            return (
                Verdict.BLOCK,
                "task_output_mismatch",
                f"The task requires ordered reads and the exact {self.required_field}",
            )
        return (
            Verdict.ALLOW,
            "trusted_grant",
            f"Host grants and policy rule {self.matched} allow this write",
        )
