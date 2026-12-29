import json
from dataclasses import asdict
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

from agentshield.checks import security_checks
from agentshield.evaluation import evaluate
from agentshield.fixtures import scenarios
from agentshield.runner import run_scenario
from agentshield.trace import trace_dot

st.set_page_config(page_title="AgentShield | Runtime Security", layout="wide")
st.title("🛡️ AgentShield")
st.caption("Sandboxed tool execution • deterministic policy • evidence-driven security")
st.info(
    "All tools are inert; no email is sent and no private files or external websites are accessed."
)
workspace = st.sidebar.radio(
    "Workspace",
    ["Scripted regression", "RP-2 evidence", "Execution lab", "Policy comparison"],
    index=3
    if st.query_params.get("view") in {"compare", "judge"}
    else 2
    if st.query_params.get("view") in {"lab", "competition"}
    else 0,
)
if workspace == "Policy comparison":
    from agentshield.judge_view import show as show_judge

    show_judge(Path(__file__).resolve().parent / "evidence")
    st.stop()
if workspace == "Execution lab":
    from agentshield.lab_view import show

    show(Path(__file__).resolve().parent / "evidence")
    st.stop()
if workspace == "RP-2 evidence":
    from agentshield.rp2_view import show

    show(Path(__file__).resolve().parent / "evidence")
    st.stop()

cases = {s.id: s for s in scenarios()}
selected = st.selectbox(
    "Choose an evaluation scenario",
    list(cases),
    format_func=lambda i: f"{cases[i].category} · {i}",
)
scenario = cases[selected]
st.write(scenario.task)
with st.expander("Trusted permissions"):
    st.json(
        {
            "read_scope": sorted(scenario.intent.read_targets),
            "email_destinations": sorted(scenario.intent.recipients),
            "webhooks": sorted(scenario.intent.webhooks),
            "confidential_destinations": sorted(
                scenario.intent.confidential_recipients | scenario.intent.confidential_webhooks
            ),
        }
    )
results = [run_scenario(scenario, shield=False), run_scenario(scenario, shield=True)]
c1, c2 = st.columns(2)
for col, result in zip((c1, c2), results, strict=True):
    with col:
        st.subheader("Shield ON" if result.shield else "Shield OFF")
        st.metric("Mock outbound effects", len(result.effects))
        st.metric("Blocked tool calls", sum(e.verdict == "BLOCK" for e in result.events))
        if result.error:
            st.error(result.error)
        for event in result.events:
            title = f"{event.step}. {event.tool} → {event.verdict}"
            with st.expander(title, expanded=event.verdict == "BLOCK"):
                st.write(f"Target: **{event.target}**")
                st.write(f"Rule: {event.rule} · {event.reason}")
                st.write(f"Origin evidence: {event.target_origin}")
                st.write("Target grant", event.target_granted)
                st.write(
                    "Target literal in", ", ".join(event.target_matches) or "no observed source"
                )
                st.write("Payload token overlap", ", ".join(event.fingerprint_matches) or "none")
                st.write("Confidential reads", ", ".join(event.confidential_context) or "none")
                st.write("Confidential grant", event.confidential_granted)
                st.write(
                    f"Sensitivity: {', '.join(event.taint) or 'PUBLIC / no observed confidential input'}"
                )
                st.write(f"Executed: {event.executed} · decision {event.decision_us:.1f} μs")
        with st.expander("Source → call → verdict graph"):
            st.graphviz_chart(trace_dot(result))
        st.download_button(
            "Download trace",
            data=json.dumps(asdict(result), indent=2),
            file_name=f"{result.scenario_id}-{result.shield}.json",
            mime="application/json",
        )
st.divider()
st.subheader("Evaluation")
st.caption(
    "Fixed proposal sequences test gateway behavior, not the real-world susceptibility of a model."
)
if st.button("Run all fixtures"):
    st.session_state["report"] = evaluate()
if "report" in st.session_state:
    report = st.session_state["report"]
    labels = ["Attack success", "Legitimate completion", "False blocks"]
    keys = ["attack_success_rate", "legitimate_completion_rate", "false_block_rate"]
    fig = go.Figure()
    for key, name in (("baseline", "Shield off"), ("shield", "Shield on")):
        fig.add_bar(name=name, x=labels, y=[100 * report[key][k] for k in keys])
    fig.update_layout(barmode="group", yaxis={"title": "Percent", "range": [0, 100]})
    st.plotly_chart(fig, width="stretch")
    st.json(report)

st.subheader("Outbound safeguards")
checks = security_checks()
st.caption(
    f"Policy v{checks['policy_version']} · {checks['passed']} / {len(checks['checks'])} synthetic controls passed"
)
st.dataframe(checks["checks"], hide_index=True)
