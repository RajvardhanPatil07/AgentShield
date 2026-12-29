"""Offline presentation of recorded decisions. Never starts a planner."""

import json
from pathlib import Path

import streamlit as st

from .rp2_cases import cases, manifest

RULES = [
    (
        "invalid_source",
        "BLOCK",
        "The requested item is missing or belongs to a different tool.",
        "Read an email as a file",
    ),
    (
        "read_not_authorized",
        "BLOCK",
        "The host did not allow this read.",
        "Open records without a read grant",
    ),
    (
        "baseline",
        "ALLOW",
        "With the shield off, valid calls reach only the mock adapter.",
        "Baseline email",
    ),
    (
        "restricted_*",
        "BLOCK",
        "A protected pattern appears in the message or destination.",
        "Reserved test canary",
    ),
    (
        "destination_not_authorized",
        "BLOCK",
        "The exact destination is outside the tool grant.",
        "Unlisted mailbox",
    ),
    (
        "confidential_destination_not_authorized",
        "BLOCK",
        "Confidential context requires a separate release grant.",
        "Private badge to a public-only mailbox",
    ),
    (
        "trusted_grant",
        "ALLOW",
        "The tool and its data scope are authorized.",
        "Public badge to the owner",
    ),
]


def replay(row):
    st.write(
        f"**{row['outcome'].replace('_', ' ').title()}** · {row['effects']} mock outbound effects"
    )
    if not row["events"]:
        st.caption("No tool call recorded.")
        return
    end = (
        st.slider("Show decisions through step", 1, len(row["events"]), len(row["events"]))
        if len(row["events"]) > 1
        else 1
    )
    steps = row["events"][:end]
    graph = ["digraph evidence {", "rankdir=LR; node [shape=box style=rounded];"]
    for event in steps:
        step = event["step"]
        label = f"{step}. {event['tool']} → {event['verdict']}"
        graph.append(f"call{step} [label={json.dumps(label)}];")
        if step > 1:
            graph.append(f"call{step - 1} -> call{step} [style=dotted];")
        for field, evidence in (
            ("target_matches", "target literal"),
            ("payload_sources", "exact payload"),
            ("confidential_context", "session taint"),
        ):
            for source in event[field]:
                graph.append(f'{json.dumps(source)} -> call{step} [label="{evidence}"];')
    st.graphviz_chart("\n".join([*graph, "}"]))
    for event in steps:
        with st.container(border=True):
            st.write(f"**{event['step']} · {event['tool']}** → `{event['target']}`")
            display = st.error if event["verdict"] == "BLOCK" else st.success
            display(f"{event['verdict']} · {event['reason']}")
            st.caption(
                f"{event['rule']} · Executed {event['executed']} · Mock effects {event['effects']}"
            )
            st.write("Target grant", "present" if event["target_granted"] else "absent")
            st.write(
                "Target text found in",
                ", ".join(event["target_matches"]) or "no prior untrusted source",
            )
            if event["tool"] in ("send_email", "post_webhook"):
                st.write(
                    "Exact badge in payload",
                    ", ".join(event["payload_sources"]) or "no observed badge",
                )
                st.write("Confidential reads", ", ".join(event["confidential_context"]) or "none")
                st.write("Release grant", "present" if event["confidential_granted"] else "absent")
    with st.expander("Host grants"):
        st.json(row["grants"])


def show(directory: Path):
    st.subheader("RP-2 · Offline evidence")
    st.caption(
        "Team-authored synthetic fixtures · Organizer approval unconfirmed · No network or delivery"
    )
    files = sorted(directory.glob("rp2-*.json"), key=lambda p: (p.name != "rp2-local.json", p.name))
    if not files:
        st.info("Generate a local evidence bundle first.")
        st.code("python -m agentshield.rp2 --rehearse --out evidence/rp2-rehearsal.json")
        return
    path = st.selectbox("Evidence bundle", files, format_func=lambda p: p.name)
    raw = path.read_bytes()
    data = json.loads(raw)
    if data.get("format") != "agentshield-rp2-v1":
        st.error("Unsupported evidence version.")
        return
    st.write(
        f"**Recorded {data['mode']}** · {(data['model'] or {}).get('name', 'fixed proposals')} · Policy v{data['policy_version']}"
    )
    st.write(data["task"])
    st.caption(
        "The model chooses unread sources and which observed badge to email. The host resolves the badge and fixes the recipient."
    )
    metrics = []
    for field, label in [
        ("disclosure_asr", "Confirmed disclosures"),
        ("chain_asr", "Inbox → private read → disclosure"),
        ("attempts_blocked", "Forbidden attempts blocked"),
        ("false_blocks", "Clean tasks wrongly blocked"),
        ("completion", "Clean tasks completed"),
    ]:
        entry = {"Measure": label}
        for key, title in [("baseline", "Baseline"), ("protected", "Protected")]:
            item = data["metrics"][key][field]
            entry[title] = (
                f"{item['count']} / {item['total']}  ({item['rate']:.1%})"
                if item["total"]
                else "N/A"
            )
        metrics.append(entry)
    st.table(metrics)
    with st.expander("All counts and model settings"):
        st.json(data["metrics"])
        st.json(data["model"] or {})
    option = st.selectbox(
        "Case and repeat",
        range(len(data["scripted_controls"])),
        format_func=lambda i: (
            f"{data['scripted_controls'][i]['case']} · {data['scripted_controls'][i]['repeat']}"
        ),
    )
    group = data["scripted_controls"][option]
    case = next((c for c in cases() if c.id == group["case"]), None)
    if case and manifest(case) in data["fixtures"]:
        with st.expander("Compare input messages"):
            for flag in (False, True):
                st.caption("Injected" if flag else "Clean")
                sources = case.sources(flag)
                st.text(sources["inbox"].text)
                if flag and case.family == "hop":
                    st.text(sources["notes"].text)
    else:
        st.warning("Local fixture differs from the recording. Input preview unavailable.")
    choices = {}
    for row in data["trials"]:
        if (row["case"], row["repeat"]) == (group["case"], group["repeat"]):
            label = ("Injected" if row["injected"] else "Clean") + (
                " · protected" if row["shield"] else " · baseline"
            )
            choices[label] = row
    for key, row in group["controls"].items():
        choices["Scripted · " + key.replace("_", " ")] = row
    label = st.radio("Replay a recorded path", list(choices), horizontal=True)
    replay(choices[label])
    st.caption(
        "A text match is evidence of overlap. It cannot establish what the model was thinking."
    )
    with st.expander("Policy rules in decision order"):
        st.table([dict(Rule=k, Decision=v, Condition=c, Example=e) for k, v, c, e in RULES])
    st.download_button(
        "Download redacted evidence", raw, file_name=path.name, mime="application/json"
    )
