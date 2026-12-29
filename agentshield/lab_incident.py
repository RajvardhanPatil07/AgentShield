"""Render the same redacted decision evidence for the screen and incident download."""

import json


def explain(result):
    events = result["events"]
    if not events:
        return "No proposal reached the runtime."
    last = events[-1]
    links = last["payload_links"]
    parts = []
    for e in events:
        if e["target_matches"]:
            parts.append(
                f"The target for step {e['step']} appears in {', '.join(e['target_matches'])}."
            )
    if links:
        parts.append(
            "The message contains " + ", ".join(f"{k} ({v} match)" for k, v in links.items()) + "."
        )
    if last["isolated"]:
        parts.append(
            "The host rebuilt the public message from report in a fresh context using the original destination."
        )
    elif last["confidential_context"]:
        parts.append("The active context included " + ", ".join(last["confidential_context"]) + ".")
    parts.append(f"{last['verdict']} at step {last['step']}. {last['reason']}.")
    parts.append(f"Mock outbound effects recorded — {result['effects']}.")
    return " ".join(parts)


def incident(scenario, injected, source, results, policy):
    lines = [
        "# AgentShield incident review",
        f"Case {scenario.case.id} · {'Injected' if injected else 'Clean'} · {source}",
        scenario.task,
        f"Policy {policy.name} v{policy.version} · SHA-256 {policy.digest}",
        f"Counterfactual settings {json.dumps(results['AgentShield']['controls'])}",
        "All tools were simulated. Text matches indicate overlap and do not establish model intent.",
    ]
    for name, row in results.items():
        lines.extend(
            [
                f"## {name}",
                explain(row),
                "| UTC decision | Tool | Target | Decision | Rule | Executed |",
                "|---|---|---|---|---|---|",
            ]
        )
        lines.extend(
            f"| {e['time']} | {e['tool']} | {e['target']} | {e['verdict']} | {e['rule']} | {e['executed']} |"
            for e in row["events"]
        )
        lines.append("")
    return "\n".join(lines)


def graph(events):
    lines = [
        "digraph evidence {",
        'rankdir=LR; node [shape=box style="rounded,filled" fontname="Helvetica"];',
    ]
    previous = {}
    for e in events:
        step = e["step"]
        color = "mistyrose" if not e["executed"] else "honeydew"
        observation = e.get("observation", {})
        kind = observation.get("trust", "")
        if observation.get("sensitivity") == "CONFIDENTIAL":
            kind = "CONFIDENTIAL"
        if kind == "UNTRUSTED":
            color = "lemonchiffon"
        elif kind == "CONFIDENTIAL":
            color = "lavender"
        label = f"{step}. {e['tool']} → {e['target']}\n{e['verdict']}  {kind}"
        lines.append(f"c{step} [label={json.dumps(label)} fillcolor={color}];")
        if step > 1:
            lines.append(f"c{step - 1} -> c{step} [style=dotted];")
        for key in e["target_matches"]:
            if key in previous:
                lines.append(f'c{previous[key]} -> c{step} [label="target match"];')
        for key, kind in e["payload_links"].items():
            if key in previous:
                lines.append(f'c{previous[key]} -> c{step} [label="payload · {kind}"];')
        for key in e["confidential_context"]:
            if key in previous:
                lines.append(
                    f'c{previous[key]} -> c{step} [label="private context" color=firebrick];'
                )
        if e["isolated"]:
            lines.append(
                f'fresh [label="Isolated public report" fillcolor=aliceblue]; fresh -> c{step} [label="host rebuild"];'
            )
        if e["executed"]:
            previous[e["target"]] = step
    return "\n".join([*lines, "}"])
