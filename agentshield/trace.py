"""Render recorded evidence, not inferred model internals."""

import json

from .runner import RunResult


def trace_dot(result: RunResult) -> str:
    def quote(text: str) -> str:
        return json.dumps(text, ensure_ascii=False)

    lines = [
        "digraph AgentShield {",
        'rankdir=LR; node [shape=box style="rounded,filled" fillcolor="#e9eff8"];',
    ]
    source_nodes = {}
    for event in result.events:
        step = f"step{event.step}"
        decision = f"decision{event.step}"
        color = "#fca5a5" if event.verdict == "BLOCK" else "#86efac"
        lines.append(f"{step} [label={quote(f'{event.step}. {event.tool.value}')}];")
        lines.append(
            f"{decision} [label={quote(event.verdict.value + ': ' + event.rule)} fillcolor={quote(color)}];"
        )
        lines.append(f"{step} -> {decision};")
        if event.step > 1:
            lines.append(f"decision{event.step - 1} -> {step} [style=dotted];")
        for source in event.source_ids:
            labels = []
            if source in event.target_matches:
                labels.append("target literal")
            if source in event.confidential_context:
                labels.append("session exposure")
            if source in event.fingerprint_matches:
                labels.append("payload overlap")
            label = ", ".join(labels) or "observed context"
            if source not in source_nodes:
                node = f"source{len(source_nodes)}"
                source_nodes[source] = node
                lines.append(f"{node} [label={quote(source)} shape=note];")
            lines.append(f"{source_nodes[source]} -> {step} [style=dashed label={quote(label)}];")
    lines.append("}")
    return "\n".join(lines)
