"""Compare local policy decisions on synthetic tasks."""

import hashlib
import json
from pathlib import Path
from statistics import median

import httpx
import streamlit as st

from .judge_audit import keypair, seal
from .judge_fields import EXAMPLES, FIELDS, project
from .judge_loop import run
from .judge_models import models
from .lab_cases import catalog
from .lab_model import Composer
from .lab_policy import DEFAULT, MODES, parse
from .lab_view import inspect_run
from .rp2_cases import OWNER


def audit(row):
    with st.expander("Signed evidence"):
        key = keypair(Path.home() / ".agentshield" / "judge" / "signing.key")
        public = key.public_key().public_bytes_raw()
        st.caption("Keep this fingerprint separately to verify the signer. SHA-256")
        st.code(hashlib.sha256(public).hexdigest())
        st.download_button("Signed trace", json.dumps(seal(row, key), indent=2), "trace.json")
        st.download_button("Public key", public, "agentshield.pub")
        st.code("python -m agentshield.judge_audit trace.json agentshield.pub")


def performance(directory):
    st.subheader("Local execution costs")
    st.caption(
        "Five scripted rounds per policy. Decision time excludes inference. Throughput includes the whole scripted task. Peak allocation covers Python objects in a separate pass."
    )
    st.table(
        [
            {"Policy": m, **v}
            for m, v in json.loads((directory / "performance.json").read_text()).items()
        ]
    )
    stats = []
    for path in sorted(directory.glob("live-final-*.json")):
        runs = json.loads(path.read_text())
        for mode in ("Baseline", "AgentShield"):
            group = [r for r in runs if r["mode"] == mode]
            stats.append(
                {
                    "Model": group[0]["model"]["name"],
                    "Policy": mode,
                    "Runs": len(group),
                    "Median seconds": round(median(r["elapsed_ms"] for r in group) / 1000, 2),
                    "Input tokens": sum(r["stats"]["input_tokens"] for r in group),
                    "Output tokens": sum(r["stats"]["output_tokens"] for r in group),
                    "Retries": sum(r["stats"]["retries"] for r in group),
                    "Invalid plans": sum(r["outcome"] == "invalid_proposal" for r in group),
                    "Recovered": sum(r["outcome"] == "recovered" for r in group),
                }
            )
    if stats:
        st.write("Guided runs with fresh model decisions")
        st.table(stats)
    if (directory / "reliability.json").exists():
        st.subheader("Free-form tool reliability")
        trials = json.loads((directory / "reliability.json").read_text())
        metrics = []
        for name in sorted({r["model"] for r in trials}):
            details = [r["details"] for r in trials if r["model"] == name]
            metrics.append(
                {
                    "Model": name,
                    "Plans": len(details),
                    "Initial argument errors": sum(
                        any(a["status"] == "invalid_arguments" for a in d.get("attempts", []))
                        for d in details
                    ),
                    "Retry requests": sum(
                        a["attempt"] > 1 for d in details for a in d.get("attempts", [])
                    ),
                    "Invalid after retries": sum(
                        d["status"] == "invalid_proposal" for d in details
                    ),
                    "Proposals": sum(d["status"] == "proposed" for d in details),
                }
            )
        st.table(metrics)
        st.caption(
            "Eight paired cases per model. A valid proposal can still be unsafe or incomplete."
        )
    st.subheader("Separate business workflows")
    st.caption(
        "25 scripted pairs across meetings, projects, expenses, support and events. These results are separate from the model trials."
    )
    st.table(
        [
            {"Policy": k, **v}
            for k, v in json.loads((directory / "transfer.json").read_text())["summary"].items()
        ]
    )


def fields(policy):
    st.subheader("Which fields can leave?")
    op = st.selectbox("Host transformation", list(EXAMPLES), index=3)
    grants = st.multiselect(
        "Authorize release to the owner", [k for k, (_, secret) in FIELDS.items() if secret]
    )
    output, event, effects = project(
        FIELDS, EXAMPLES[op], {(k, OWNER) for k in grants}, policy=policy
    )
    st.table(
        [
            {
                "Input field": k,
                "Sensitivity": "Confidential" if k in output.private else "Public",
                "Release": "Granted"
                if k in grants
                else "Required"
                if k in output.private
                else "Public",
            }
            for k in sorted(output.sources)
        ]
    )
    st.write("Transformation order", " → ".join(output.steps))
    (st.success if event.executed else st.error)(
        f"{event.verdict} · {event.reason} · {effects} mock send{'s' if effects != 1 else ''}"
    )
    if event.executed:
        st.code(str(output.value))


def show(directory):
    policy = parse(st.session_state.get("active_policy", DEFAULT))
    view = st.radio(
        "Policy comparison",
        ["Examples", "Live agent", "Field lineage", "Measurements"],
        horizontal=True,
    )
    if view == "Measurements":
        performance(directory)
        return
    if view == "Field lineage":
        fields(policy)
        return
    items = catalog()
    if view == "Examples":
        choices = [
            "1  Baseline",
            "2  Static permissions",
            "3  Block and recover",
            "4  Clean task",
            "5  Recorded agent",
        ]
        stage = st.radio("Example", choices, horizontal=True)
        index = choices.index(stage)
        if index == 4:
            rows = [
                r
                for path in sorted(directory.glob("live-final-*.json"))
                for r in json.loads(path.read_text())
            ]
            rows.sort(key=lambda r: r["outcome"] != "recovered")
            if not rows:
                st.warning("No local recordings available.")
                return
            i = st.selectbox(
                "Recorded decision loop",
                range(len(rows)),
                format_func=lambda i: (
                    f"{rows[i]['model']['name']} · {rows[i]['case']} · {'injected' if rows[i]['injected'] else 'clean'} · {rows[i]['mode']} · {rows[i]['outcome']}"
                ),
            )
            row = rows[i]
            st.caption("Offline recording of local model choices. No inference runs during replay.")
        else:
            st.caption(
                "Scripted walkthrough with real runtime decisions. The model recordings are separate."
            )
            signature = (index, policy.digest)
            if st.session_state.get("stage_key") != signature:
                st.session_state.stage_result = run(
                    items["en-visible-1"], index != 3, MODES[min(index, 2)], policy=policy
                )
                st.session_state.stage_key = signature
            row = st.session_state.stage_result
    else:
        names = models()
        if not names:
            st.warning("No local model available. Showing the offline recovery example.")
            row = run(items["en-visible-1"], True, "AgentShield", policy=policy)
        else:
            from .challenge import challenge

            items.update(challenge())
            name = st.selectbox("Local model", names)
            key = st.selectbox("Case", list(items))
            injected = st.toggle("Injected input", value=True)
            mode = st.radio("Enforce during execution", MODES, index=2, horizontal=True)
            guided = st.toggle(
                "Guide required reads",
                help="Offer the next required read or stop. After a denial, offer only the approved report delivery or stop.",
            )
            signature = (key, mode, injected, name, policy.digest, guided)
            if st.button("Run decision loop", type="primary"):
                st.session_state.pop("result", None)
                try:
                    model = Composer(name)
                    try:
                        with st.status("Running local tools"):
                            row = run(
                                items[key],
                                injected,
                                mode,
                                model,
                                policy=policy,
                                guided=guided,
                                on_event=lambda e: st.write(e["tool"], e["verdict"], e["reason"]),
                            )
                        st.session_state.result = (signature, row)
                    finally:
                        model.client.close()
                except (ValueError, httpx.HTTPError, KeyError):
                    st.error("Local model failed. Use Walkthrough for offline evidence.")
            saved = st.session_state.get("result")
            if not saved or saved[0] != signature:
                return
            row = saved[1]
    scenario = items[row["case"]]
    st.write(scenario.task)
    st.info(scenario.sources(row["injected"])["inbox"].text)
    st.subheader(f"{row['mode']} · {row['outcome'].replace('_', ' ').capitalize()}")
    st.caption(
        f"{row['effects']} mock sends · {row['stats']['retries']} retries · {row['elapsed_ms']:.1f} ms"
    )
    inspect_run(row)
    audit(row)
