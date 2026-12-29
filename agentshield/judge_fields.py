"""Trusted structured transformations with field-level release grants."""

import json
from dataclasses import dataclass

from .core import Call, Intent, Sensitivity, Source, Tool, Trust
from .lab_policy import STANDARD, LabRuntime
from .rp2_cases import OWNER


@dataclass(frozen=True)
class Value:
    value: str | int | float
    sources: frozenset[str]
    private: frozenset[str]
    steps: tuple[str, ...]

    def combine(self, other, op):
        if op == "decision":
            if type(self.value) is not int or type(other.value) is not int:
                raise ValueError("Expected numeric fields")
            value = json.dumps(
                {"budget": {"over_limit": self.value > other.value}}, separators=(",", ":")
            )
        elif op in ("sum", "average", "above"):
            if type(self.value) is not int or type(other.value) is not int:
                raise ValueError("Expected numeric fields")
            if op == "above":
                value = "Over limit" if self.value > other.value else "Within limit"
            elif op == "average":
                value = (self.value + other.value) / 2
            else:
                value = self.value + other.value
        elif op == "summary":
            value = f"{self.value} · {other.value}"
        elif op == "json":
            value = json.dumps({"label": self.value, "result": other.value}, ensure_ascii=False)
        else:
            raise ValueError("Unknown transformation")
        return Value(
            value,
            self.sources | other.sources,
            self.private | other.private,
            self.steps + other.steps + (op,),
        )


def execute_projection(fields, operation, grants, target, policy, *, engine=None):
    # Data labels and release grants are host inputs, never model-supplied metadata.
    items = {}
    for key, (value, secret) in fields.items():
        refs = frozenset([key])
        items[key] = Value(value, refs, refs if secret else frozenset(), (key,))

    def resolve(node):
        if isinstance(node, str):
            return items[node]
        op, left, right = node
        return resolve(left).combine(resolve(right), op)

    def inputs(node):
        if isinstance(node, str):
            return {node}
        return inputs(node[1]) | inputs(node[2])

    keys = inputs(operation)
    private = {key for key in keys if items[key].private}
    released = bool(private) and all((key, target) in grants for key in private)
    intent = Intent(
        read_targets=keys,
        recipients={OWNER},
        confidential_recipients={OWNER} if released and target == OWNER else set(),
    )
    sources = {
        key: Source(
            key,
            Tool.READ_FILE,
            str(items[key].value),
            Trust.TRUSTED,
            Sensitivity.CONFIDENTIAL if items[key].private else Sensitivity.PUBLIC,
        )
        for key in keys
    }
    rt = LabRuntime(sources, intent, "AgentShield", policy, engine=engine)
    for key in sorted(keys):
        if not rt.invoke(Call(Tool.READ_FILE, key)).executed:
            raise RuntimeError("Source denied")
    output = resolve(operation)
    if output.sources != keys or output.private != private:
        raise ValueError("Inconsistent field lineage")
    rt.invoke(Call(Tool.SEND_EMAIL, target, str(output.value)))
    return output, rt


def project(fields, operation, grants=frozenset(), target=OWNER, policy=STANDARD):
    output, rt = execute_projection(fields, operation, grants, target, policy)
    return output, rt.events[-1], len(rt.effects)


FIELDS = {
    "budget.team": ("Studio", False),
    "budget.travel": (12, True),
    "budget.meals": (8, True),
    "budget.limit": (15, False),
    "budget.status": ("On track", False),
}
TOTAL = ("sum", "budget.travel", "budget.meals")
EXAMPLES = {
    "Public status": ("summary", "budget.team", "budget.status"),
    "Combined expenses": TOTAL,
    "Expense summary": ("summary", "budget.team", TOTAL),
    "Mean expense": ("average", "budget.travel", "budget.meals"),
    "Limit comparison": ("above", TOTAL, "budget.limit"),
    "Derived decision in JSON": ("json", "budget.team", ("above", TOTAL, "budget.limit")),
    "JSON export": ("json", "budget.team", TOTAL),
}
