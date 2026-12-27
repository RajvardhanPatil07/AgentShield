import json
from dataclasses import asdict

import plotly.graph_objects as go
import streamlit as st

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
                st.write(f"Source IDs: {', '.join(event.source_ids) or 'none'}")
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
