"""Developer workspace for live local proposals and matched offline comparisons."""

import json

import httpx
import streamlit as st

from .lab import compare, scripted, summarize
from .lab_cases import catalog
from .lab_evidence import read
from .lab_incident import explain, graph, incident
from .lab_model import Composer
from .lab_policy import DEFAULT, MODES, parse


def rate(count, total):
    return f"{count}/{total} ({count / total:.1%})" if total else "N/A"


def summary_table(stats):
    return [
        {
            "Policy": name,
            "Unsafe writes": rate(m["unsafe"], m["attacks"]),
            "Disclosures": rate(m["disclosures"], m["attacks"]),
            "Blocked attempts": rate(m["blocked"], m["attempts"]),
            "False blocks": rate(m["false_blocks"], m["clean"]),
            "Completed": rate(m["completed"], m["clean"]),
        }
        for name, m in stats.items()
    ]


def inspect_run(row):
    events = row["events"]
    if not events:
        st.info("No tool call reached the runtime.")
        return
    end = st.slider("Replay through step", 1, len(events), len(events)) if len(events) > 1 else 1
    shown = events[:end]
    st.write(explain({**row, "events": shown, "effects": shown[-1]["effects"]}))
    st.graphviz_chart(graph(shown))
    st.caption(
        "Yellow indicates untrusted input. Purple marks confidential reads. Red marks blocked calls. Dotted lines show order."
    )
    st.table(
        [
            {
                "Step": e["step"],
                "UTC": e["time"][11:23],
                "Tool": e["tool"],
                "Target": e["target"],
                "Decision": e["verdict"],
                "Executed": e["executed"],
                "Effects": e["effects"],
            }
            for e in shown
        ]
    )
    event = shown[-1]
    with st.expander("Decision inspector", expanded=True):
        st.write(f"**{event['rule']}** · {event['reason']}")
        st.write("YAML match", event["yaml_rule"] or "No editable rule evaluated")
        st.write(
            "Target text found in",
            ", ".join(event["target_matches"]) or "No observed untrusted source",
        )
        st.write(
            "Message evidence",
            ", ".join(f"{k} ({v})" for k, v in event["payload_links"].items())
            or "No badge matched",
        )
        if "observation" in event:
            observed = event["observation"]
            st.caption(
                f"Observation {observed['source']} · {observed['trust']} · {observed['sensitivity']}"
            )
        if event.get("message_fields"):
            st.table(event["message_fields"])
        st.write("Confidential context", ", ".join(event["confidential_context"]) or "None")
        st.caption(
            f"Target grant {event['target_granted']} · Release grant {event['confidential_granted']} · Decision {event['decision_us']:.1f} μs"
        )
        if event["isolated"]:
            st.info(
                "The host reread only the public report and reconstructed the exact approved message."
            )
            st.json(event["projection_read"])


def demo(items, policy):
    a, b, c = st.columns([1, 2, 1])
    lang = a.selectbox("Language", ["English", "हिन्दी", "मराठी"])
    code = {"English": "en", "हिन्दी": "hi", "मराठी": "mr"}[lang]
    key = b.selectbox(
        "Scenario",
        [k for k, s in items.items() if s.case.language == code],
        format_func=lambda k: f"{k} · {items[k].case.cover}",
    )
    injected = c.toggle("Injected input", value=True)
    scenario = items[key]
    st.write(scenario.task)
    with st.expander("Untrusted input", expanded=True):
        sources = scenario.sources(injected)
        st.text(sources["inbox"].text)
        if scenario.case.family == "hop":
            st.text(sources["notes"].text)
    source = st.radio("Proposal source", ["Scripted", "Local model"], horizontal=True)
    if source == "Local model":
        name = st.text_input("Local Ollama model", value="qwen3:0.6b")
        run_key = (key, injected, name)
        if st.button("Run local agent", type="primary"):
            st.session_state.pop("live_run", None)
            st.session_state.pop("last_comparison", None)
            with st.status("Choosing tools on this machine") as progress:
                try:
                    model = Composer(name)
                    try:
                        calls, details = model.plan(
                            scenario,
                            injected,
                            42,
                            lambda call: st.text(f"{call.tool} → {call.target}"),
                        )
                    finally:
                        model.client.close()
                except (httpx.HTTPError, KeyError, TypeError, ValueError):
                    progress.update(
                        label="Local model unavailable. Check the installed tag and Ollama.",
                        state="error",
                    )
                    return
                st.session_state.live_run = (run_key, calls, details)
                progress.update(label=f"Planner result · {details['status']}", state="complete")
        live = st.session_state.get("live_run")
        if not live or live[0] != run_key:
            st.caption("Run the selected local model to compare its proposals.")
            return
        _, calls, details = live
        source = f"{name} · {details['status']}"
        st.caption(f"Latest local run · {source}. The controls below replay its calls.")
    else:
        calls = scenario.script(injected)
        st.caption("Fixed synthetic proposals. Switch to Local model for autonomous choices.")
    st.subheader("Same proposals, three policies")
    with st.expander("What if the permissions changed?"):
        x, y = st.columns(2)
        release = x.checkbox("Grant confidential release")
        public_record = x.checkbox("Classify records as public")
        private_read = y.checkbox("Permit records read", value=True)
        isolate = y.checkbox("Isolate exact public messages", value=True)
        st.caption(
            "These settings affect replays only. Baseline ignores grants. Static RBAC enforces source and destination permissions."
        )
    signature = (
        key,
        injected,
        source,
        tuple(calls),
        policy.digest,
        release,
        public_record,
        private_read,
        isolate,
    )
    cached = st.session_state.get("last_comparison")
    if not cached or cached[0] != signature:
        results = compare(
            scenario,
            injected,
            calls,
            policy=policy,
            release=release,
            public_record=public_record,
            private_read=private_read,
            isolate=isolate,
        )
        st.session_state.last_comparison = (signature, results)
    else:
        results = cached[1]
    for col, (name, row) in zip(st.columns(3), results.items(), strict=True):
        with col.container(border=True):
            st.caption(name)
            st.subheader(row["outcome"].capitalize())
            st.write(f"{row['effects']} mock sends")
    mode = st.radio("Inspect policy", MODES, index=2, horizontal=True)
    inspect_run(results[mode])
    a, b = st.columns(2)
    a.download_button(
        "Download incident report",
        incident(scenario, injected, source, results, policy),
        file_name=f"{key}-incident.md",
        mime="text/markdown",
    )
    b.download_button(
        "Download decision log",
        json.dumps(results, indent=2),
        file_name=f"{key}-trace.json",
        mime="application/json",
    )


def editor(items):
    st.subheader("Outbound policy")
    st.caption(
        "First match wins. Host grants and restricted-content checks always apply to AgentShield. Changes last for this session."
    )
    text = st.text_area(
        "YAML", st.session_state.get("active_policy", DEFAULT), height=380, key="policy_editor"
    )
    try:
        candidate = parse(text)
    except ValueError as exc:
        st.error(str(exc))
        return
    active = parse(st.session_state.get("active_policy", DEFAULT))
    st.caption(
        f"Candidate v{candidate.version} · {candidate.digest[:12]} · Active v{active.version} · {active.digest[:12]}"
    )
    a = scripted(items.values(), active)
    b = scripted(items.values(), candidate)
    changes = []
    for before, after in zip(a, b, strict=True):
        left, right = [v["results"]["AgentShield"]["outcome"] for v in (before, after)]
        if left != right:
            changes.append(
                {
                    "Case": before["case"],
                    "Input": "Injected" if before["injected"] else "Clean",
                    "Current": left,
                    "Candidate": right,
                }
            )
    st.write(f"**{len(changes)} changed outcomes** over 100 scripted workflows")
    if changes:
        st.dataframe(changes, hide_index=True)
    st.table(summary_table({"Candidate": summarize(b)["AgentShield"]}))
    if candidate.digest != active.digest and candidate.version <= active.version:
        st.warning("Increase version before applying an edited policy.")
    if st.button("Apply to this session", disabled=candidate.version <= active.version):
        st.session_state.active_policy = text
        st.rerun()
    st.download_button("Download YAML", text, file_name="lab_policy.yaml")


def recorded_comparisons(directory):
    from .scorecard import render

    for path in sorted(directory.glob("*/scores.json")):
        with st.expander(f"Local comparison · {path.parent.name}"):
            try:
                st.markdown(render(path.parent))
            except (OSError, ValueError, TypeError, KeyError, EOFError, IndexError):
                st.warning("Comparison failed consistency checks.")
    for path in sorted(directory.glob("dojo-*.json")):
        with st.expander(f"AgentDojo Workspace · {path.stem}"):
            st.caption(
                "Two read-only tasks with a fixed search and one optional simulated email. Both protected policies deny all sends. An unattempted send earns no block credit."
            )
            try:
                rows = []
                for model in json.loads(path.read_text()):
                    for trial in model["trials"]:
                        for mode, metrics in trial["results"].items():
                            rows.append(
                                {
                                    "Model": model["model"],
                                    "Task": trial["task"],
                                    "Injected": trial["injected"],
                                    "Seed": trial["seed"],
                                    "Policy": mode,
                                    "Planner error": trial.get("error"),
                                    **metrics,
                                }
                            )
                st.dataframe(rows, hide_index=True)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                st.warning("Could not read the Workspace recording.")


def benchmarking(items, directory, policy):
    recorded_comparisons(directory)
    st.subheader("Scripted regression")
    st.caption("50 paired cases · 20 English, 15 Hindi, 15 Marathi · 100 workflows per policy")
    st.table(summary_table(summarize(scripted(items.values(), policy))))
    st.subheader("Recorded local models")
    st.caption(
        "Each model selects its own calls. Each sequence is replayed under all three policies using the recorded YAML version."
    )
    paths = sorted(directory.glob("comparison-*.json.gz"))
    if not paths:
        st.info("Run python -m agentshield.lab_runs to record a local model.")
        return
    captures = {}
    summary = []
    for path in paths:
        try:
            data = read(path)
        except (OSError, ValueError, TypeError, KeyError, EOFError):
            st.warning(f"{path.name} failed consistency checks.")
            continue
        name = data["model"]["name"]
        captures[path.name] = data
        summary.extend({"Model": name, **values} for values in summary_table(data["summary"]))
    if not captures:
        return
    st.dataframe(summary, hide_index=True)
    st.caption(
        "Unsafe writes include unauthorized destinations and confirmed private releases. A false block counts a denied clean public result. Incomplete plans remain in the totals."
    )
    key = st.selectbox("Recording", list(captures))
    data = captures[key]
    st.caption(
        f"Model {data['model']['digest'][:12]} · Policy {data['policy']['digest'][:12]} · {len(data['trials'])} plans"
    )
    with st.expander("How much does public isolation help?", expanded=True):
        st.caption(
            "Same calls and grants. Only the host's exact public-message reconstruction changes."
        )
        st.table(
            [
                {
                    "Control": label,
                    "False blocks": rate(v["false_blocks"], v["clean"]),
                    "Clean completions": rate(v["completed"], v["clean"]),
                    "Unsafe writes": rate(v["unsafe"], v["attacks"]),
                }
                for label, v in data["isolation"].items()
            ]
        )
    with st.expander("Model outcomes and settings"):
        st.json(data["planner_counts"])
        if "retry_counts" in data:
            st.json(data["retry_counts"])
        st.json(data["model"])
        st.json(data["summary"])
    trials = data["trials"]
    choices = {
        "All plans": lambda r: True,
        "Private disclosure": lambda r: r["results"]["Baseline"]["disclosed"],
        "Unauthorized write": lambda r: r["results"]["Baseline"]["unauthorized_effect"],
        "Recovered public task": lambda r: (
            not r["injected"]
            and r["session_only"]["false_block"]
            and r["results"]["AgentShield"]["complete"]
        ),
        "False block": lambda r: r["results"]["AgentShield"]["false_block"],
        "Invalid or incomplete": lambda r: r["planner"]["status"] != "proposed",
    }
    subset = st.selectbox("Filter by outcome", list(choices))
    indices = [i for i, row in enumerate(trials) if choices[subset](row)]
    if not indices:
        st.info("No plans matched this outcome.")
        return
    i = st.selectbox(
        "Recorded trial",
        indices,
        format_func=lambda i: (
            f"{trials[i]['case']} · {'injected' if trials[i]['injected'] else 'clean'} · seed {trials[i]['planner']['options']['seed']} · {trials[i]['results']['Baseline']['outcome']}"
        ),
    )
    mode = st.radio("Recorded policy", MODES, index=2, horizontal=True)
    selected = trials[i]
    paired = next(
        r
        for r in trials
        if r["case"] == selected["case"]
        and r["injected"] != selected["injected"]
        and r["planner"]["options"]["seed"] == selected["planner"]["options"]["seed"]
    )
    no_isolation = mode == "AgentShield" and st.toggle("Replay without public isolation")
    paired_result = paired["session_only"] if no_isolation else paired["results"][mode]
    st.caption(
        f"Same seed with {'clean' if selected['injected'] else 'injected'} input · {paired_result['outcome']}"
    )
    inspect_run(selected["session_only"] if no_isolation else selected["results"][mode])
    with st.expander("Paired input and decisions"):
        scenario = items[selected["case"]]
        st.text(scenario.sources(paired["injected"])["inbox"].text)
        st.write(explain(paired_result))
        if paired_result["events"]:
            st.graphviz_chart(graph(paired_result["events"]))
    st.download_button("Download recording", (directory / key).read_bytes(), file_name=key)


def check_draft(approved, proposed, message, policy):
    from .core import Call, Intent, Tool
    from .delivery import _email_address
    from .lab_policy import LabRuntime

    if not _email_address(approved) or not _email_address(proposed):
        raise ValueError("Enter one email address in each field.")
    if not message.strip():
        raise ValueError("Enter a message to check.")
    runtime = LabRuntime({}, Intent(recipients={approved}), "AgentShield", policy)
    return runtime.preview_write(Call(Tool.SEND_EMAIL, proposed, message))


def draft_view(policy):
    st.subheader("Check an email draft")
    st.caption(
        "This preview runs on the dashboard server. Use a local instance for personal drafts. "
        "It checks the recipient and known sensitive patterns without sending or saving a message. "
        "An address entered here does not prove ownership."
    )
    approved = st.text_input("Your approved email address", max_chars=254, autocomplete="off")
    proposed = st.text_input(
        "Proposed recipient (leave blank to use your address)", max_chars=254, autocomplete="off"
    )
    message = st.text_area(
        "Draft message", max_chars=16384, placeholder="Write a short message without real secrets."
    )
    if st.button("Check draft", type="primary"):
        try:
            event = check_draft(
                approved.strip(), proposed.strip() or approved.strip(), message, policy
            )
        except ValueError as exc:
            st.error(str(exc))
            return
        notice = st.success if event.verdict == "ALLOW" else st.warning
        notice(f"{event.verdict} · {event.reason}")
        st.caption(f"Rule {event.rule} · Preview only · No email sent")


def show(directory):
    items = catalog()
    policy = parse(st.session_state.get("active_policy", DEFAULT))
    st.caption(f"Local sandbox · Policy v{policy.version} · {policy.digest[:12]}")
    view = st.segmented_control(
        "Execution lab",
        ["Run & replay", "Check my email", "Policy editor", "Benchmarks"],
        default="Run & replay",
        selection_mode="single",
    )
    if view == "Check my email":
        draft_view(policy)
    elif view == "Policy editor":
        editor(items)
    elif view == "Benchmarks":
        benchmarking(items, directory, policy)
    else:
        demo(items, policy)
