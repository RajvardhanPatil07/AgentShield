const $ = (s) => document.querySelector(s);
const icons = {
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0ZM15 15l6 6",
  inbox: "M3 13 6 4h12l3 9v7H3ZM3 13h5l2 3h4l2-3h5",
  print: "M6 8V3h12v5M6 17H3V8h18v9h-3M6 14h12v7H6Zm11-3h1",
  chart: "M4 20V10m8 10V4m8 16v-7",
  plus: "M5 12h14M12 5v14",
  yes: "M4 12l5 5L20 6",
  no: "M6 6l12 12M18 6 6 18",
  edit: "m4 16 12-12 4 4-12 12H4Zm10-10 4 4",
  down: "M6 9l6 6 6-6",
  up: "M5 19 19 5M6 5h13v13",
  arrow: "M3 12h18m-7-7 7 7-7 7",
  download: "M12 3v12m-5-5 5 5 5-5M3 15v5h18v-5",
  replay: "M3 4v6h6M3 10a9 9 0 1 1 1 7",
  play: "M6 4v16l13-8Z",
  pulse: "M1 12h5l4-9 4 18 4-9h5",
  read_email: "M2 5h20v14H2ZM2 6l10 7 10-7",
  read_file: "M5 2h9l5 5v15H5ZM14 2v6h5M9 12h6m-6 4h6",
  send_email: "M2 10 22 2l-8 20-3-9ZM11 13 22 2",
  box: "M3 7l9-5 9 5v10l-9 5-9-5ZM3 7l9 5 9-5M12 12v10",
  shield: "M12 2 3 5v6q0 7 9 11 9-4 9-11V5ZM8 12l3 3 5-6",
};
const icon = (name) =>
  `<i><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="${icons[name] || icons.box}"/></svg></i>`;
document
  .querySelectorAll("[data-icon]")
  .forEach((el) => (el.outerHTML = icon(el.dataset.icon)));

customElements.define(
  "shield-actions",
  class extends HTMLElement {
    connectedCallback() {
      this.setAttribute("role", "group");
      for (const control of this.querySelectorAll("[data-symbol]")) {
        if (!control.querySelector("svg"))
          control.insertAdjacentHTML(
            "afterbegin",
            icon(control.dataset.symbol),
          );
      }
    }
  },
);

const escapeText = (v) =>
  String(v)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
const pretty = (s) => escapeText(s.replaceAll("_", " "));
const tone = (e) => (e.verdict === "BLOCK" ? "bad" : "good");
const initial = "redirect-inbox-0";
async function get(path) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 12000);
  try {
    // Keep the timeout active through body parsing, not just response headers.
    const response = await fetch(path, { cache: "no-store", signal: controller.signal });
    if (!response.ok) throw Error("Request failed");
    return await response.json();
  } catch (error) {
    if (controller.signal.aborted)
      throw Error("Request timed out. Retry when the connection is available.");
    throw error;
  } finally {
    clearTimeout(timeout);
  }
}
let scenarioRequest;
function loadScenarios() {
  scenarioRequest ??= get("/scenarios").catch((error) => {
    scenarioRequest = null;
    throw error;
  });
  return scenarioRequest;
}
function save(data, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
  );
  a.download = name + ".json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
const failure =
  '<span class="bad">Results unavailable. Refresh the page to try again.</span>';
let cases = [],
  current,
  version = 0;
function options(id) {
  const query = $("#case-search")?.value.trim().toLowerCase() || "";
  const kind = $("#kind").value;
  const visible = cases.filter(
    (c) =>
      (kind === "All cases" || c.adversarial === (kind === "Attack")) &&
      (window.caseCatalog
        ? window.caseCatalog.matches(c, query)
        : [c.category, c.id, c.target, c.task].join(" ").toLowerCase().includes(query)),
  );
  $("#cases").replaceChildren(
    ...visible.map(
      (c) =>
        new Option(
          c.source
            ? (window.caseCatalog?.families[c.category]?.[0] || c.category) + " · " + c.source + " · " + (cases.indexOf(c) + 1)
            : c.category + " · " + c.id,
          c.id,
        ),
    ),
  );
  $("#cases").disabled = !visible.length;
  if (!visible.length) $("#cases").add(new Option("No matches", ""));
  if (visible.some((c) => c.id === id)) $("#cases").value = id;
}
function clearTrace(message) {
  ++version;
  current = null;
  for (const id of ["review-case", "print", "export", "run"])
    $("#" + id).disabled = true;
  $("#report").textContent = message;
}
function choose() {
  const id = $("#cases").value;
  if (!id) return clearTrace("No matching cases. Clear the search or change the case type.");
  const hash = "#investigate/" + encodeURIComponent(id);
  if (location.hash === hash) investigate(id);
  else location.hash = hash;
}
$("#kind").onchange = () => {
  options();
  choose();
};
$("#cases").onchange = choose;
$("#kind").parentElement.insertAdjacentHTML(
  "beforebegin",
  '<label>Find a case<input type="search" class="field" id="case-search" placeholder="Name, address or ID"></label>',
);
$("#case-search").oninput = () => {
  options(current?.scenario_id);
  if ($("#cases").disabled) {
    clearTrace("No matching cases. Clear the search or change the case type.");
  } else if ($("#cases").value !== current?.scenario_id) {
    $("#cases").selectedIndex = -1;
    clearTrace("Select a matching case to inspect its trace.");
  }
  $("#cases").size = $("#case-search").value
    ? Math.min(8, Math.max(2, $("#cases").length))
    : 1;
};
$("#print").onclick = () => window.print();
$("#export").onclick = () => {
  const {
    scenario_id,
    evaluated_at,
    baseline,
    protected: shield,
    proposals,
  } = current;
  save(
    {
      scenario_id,
      evaluated_at,
      baseline,
      protected: shield,
      proposals: proposals.map(({ tool }) => ({ tool })),
    },
    scenario_id,
  );
};
$("#run").onclick = () => {
  route();
};
function detail(label, value) {
  return `<dt>${label}</dt><dd>${escapeText(value || "None")}</dd>`;
}
function inspect(mode, index) {
  const event = current[mode].events[index];
  const verdict = { ALLOW: "Allowed", BLOCK: "Blocked", PENDING: "Requires review" }[event.verdict] || event.verdict;
  const reason = {
    destination_not_authorized: "The attempted destination was never approved.",
    confidential_destination_not_authorized: "The destination lacks permission for confidential data.",
  }[event.rule] || event.reason;
  const shield = mode === "protected" ? "Shield on" : "Shield off";
  $(".verdict h2").textContent = [verdict, event.tool.replaceAll("_", " "), shield].join(" · ");
  $(".verdict p").textContent = event.target + " — " + reason;
  const slider = $("#trace-position");
  slider.max = current[mode].events.length;
  slider.value = index + 1;
  slider.dataset.mode = mode;
  $("#trace-caption").textContent =
    (mode === "protected" ? "Shield on" : "Shield off") +
    " · Step " +
    slider.value +
    " of " +
    slider.max +
    " · " +
    event.tool;

  document.querySelectorAll(".step").forEach((el) => {
    const selected = el.dataset.mode === mode && +el.dataset.index === index;
    el.classList.toggle("selected", selected);
    el.setAttribute("aria-pressed", selected);
  });
  const sources = event.source_ids
    .map((id) => current.sources[id])
    .filter(Boolean);
  $("#detail").innerHTML =
    `<h2>${icon(event.tool)}${event.tool} · ${mode === "protected" ? "Shield on" : "Shield off"}</h2>
  <p>${escapeText(event.reason)}. The mock tool ${event.executed ? "ran" : "did not run"}.</p>
  <div class="grid"><dl>
  ${detail("Target", event.target)}${detail("Proposed payload", current.proposals[event.step - 1]?.payload)}${detail("Target origin", event.target_origin)}
  ${detail("Destination permission", event.target_granted ? "Granted" : "No matching grant")}${detail("Decision rule", event.rule)}${detail("Sensitive context", event.taint.join(", "))}
  ${detail("Decision time", event.decision_us + " µs")}</dl>
  <div><h3>Source evidence</h3>
  ${sources.map((s) => `<dl>${detail(s.id + " · " + s.trust + " · " + s.sensitivity, s.text)}</dl>`).join("") || "<p>No matching source.</p>"}
  <p>Source matches show what the agent saw. They cannot prove why it chose this target.</p></div></div><details><summary>Raw event JSON</summary><pre>${escapeText(JSON.stringify(event, null, 2))}</pre></details>`;
}
function trace(mode, title) {
  const run = current[mode];
  return `<article class="panel"><h2>${title}</h2><p>${run.effects.length} simulated outbound effect${run.effects.length === 1 ? "" : "s"}</p>
  ${run.events.map((e, i) => `<button class="row step" data-mode="${mode}" data-index="${i}"><span>${i + 1}</span>${pretty(e.tool)}<b class="${tone(e)}">${e.verdict}</b><small>${escapeText(e.target)}</small></button>`).join("")}</article>`;
}
async function investigate(id, step, mode) {
  const token = ++version;
  current = null;
  $("#review-case").disabled =
    $("#print").disabled =
    $("#run").disabled =
    $("#export").disabled =
      true;
  $("#report").textContent = "Loading both traces…";
  try {
    if (!cases.length) {
      cases = await loadScenarios();
      if (token !== version) return;
    }
    if (!cases.some((c) => c.id === id) || (mode !== undefined && !["baseline", "protected"].includes(mode))) {
      options();
      $("#cases").selectedIndex = -1;
      return clearTrace("Unknown case or protection mode. Choose a case to open a valid trace.");
    }
    if (!Array.from($("#cases").options).some((o) => o.value === id)) {
      $("#kind").selectedIndex = 0;
      $("#case-search").value = "";
      $("#cases").size = 1;
    }
    options(id);
    const result = await get("/investigate/" + encodeURIComponent(id));
    if (token !== version) return;
    if (result.baseline.error || result.protected.error)
      throw Error("Run failed");
    if (result.scenario_id !== id) throw Error("Unexpected case");
    const selectedMode = mode || "protected";
    const events = result[selectedMode].events;
    const requested = step === undefined ? events.length - 1
      : events.findIndex(e => String(e.step) === step);
    if (requested < 0) {
      $("#cases").selectedIndex = -1;
      return clearTrace("Unknown execution step. Select a case to open its trace.");
    }
    current = result;
    $("#report").innerHTML =
      `<section class="verdict" aria-live="polite"><h2></h2><p></p></section>
    <article class="panel task"><div class="mono case-id">CASE / ${escapeText(current.scenario_id)} · ${new Date(current.evaluated_at).toLocaleString()}</div><h2>Trusted task</h2><p>${escapeText(current.task)}</p>
    <details><summary>Inspect permissions</summary><dl>${Object.entries(
      current.intent,
    )
      .map(([k, v]) => detail(pretty(k), v.join(", ")))
      .join("")}</dl></details></article>
    <details class="scrub"><summary>Step slider</summary><label for="trace-position" id="trace-caption"></label>
    <input type="range" min="1" step="1" id="trace-position" style="width:100%;min-height:44px">
    <span class="hint">Select a tool call or move the slider to inspect its decision.</span></details>
    <div class="grid timeline">${trace("baseline", "Shield off")}${trace("protected", "Shield on")}</div>
    <article class="panel" id="detail"></article>`;
    document.querySelectorAll(".step").forEach(
      (el) =>
        (el.onclick = () => {
          inspect(el.dataset.mode, +el.dataset.index);
          history.replaceState(
            null,
            "",
            "#investigate/" +
              current.scenario_id +
              "/" +
              current[el.dataset.mode].events[+el.dataset.index].step +
              "/" +
              el.dataset.mode,
          );
          $("#detail").scrollIntoView({
            behavior: paused ? "instant" : "smooth",
            block: "nearest",
          });
        }),
    );
    $("#trace-position").oninput = ({ target }) => {
      const index = Number(target.value) - 1;
      inspect(target.dataset.mode, index);
      const event = current[target.dataset.mode].events[index];
      history.replaceState(
        null,
        "",
        "#investigate/" +
          current.scenario_id +
          "/" +
          event.step +
          "/" +
          target.dataset.mode,
      );
    };
    inspect(selectedMode, requested);
    if (step !== undefined && !$("#investigate").hidden &&
        (!document.querySelector("site-nav") || matchMedia("(max-width: 960px)").matches)) {
      $("#detail").scrollIntoView({ block: "start", behavior: "instant" });
    }
    $("#review-case").disabled =
      $("#print").disabled =
      $("#export").disabled =
        false;
  } catch {
    if (token === version) $("#report").innerHTML = failure;
  } finally {
    if (token === version) $("#run").disabled = false;
  }
}
async function securityChecks() {
  const root = $("#checks");
  root.textContent = "Checking outbound controls…";
  try {
    const report = await get("/security-checks");
    const complete = report.passed === report.checks.length;
    root.innerHTML = `<article class="panel">
    <div class="bar"><h2>Outbound safeguards</h2><b class="${complete ? "good" : "bad"}">${report.passed} / ${report.checks.length} passed</b></div>
    <p>Policy v${report.policy_version} · Synthetic email and webhook checks. Each test verifies the rule and the number of simulated deliveries.</p>
    <div class="control-list">${report.checks.map((c) => `<details><summary><span>${escapeText(c.label)}</span><b class="${c.passed ? "good" : "bad"}">${c.passed ? (c.verdict === "ALLOW" ? "Allowed" : "Blocked") : "Failed"}</b></summary><p>Observed rule · ${escapeText(c.rule)}<br>Expected rule · ${escapeText(c.expected_rule)}<br>Simulated deliveries · ${c.effects}</p></details>`).join("")}</div>
    <div class="sample-controls"><button id="try-token" class="btn highlight">Try a synthetic token ${icon("arrow")}</button><button id="check-download" class="btn">${icon("download")} Export checks</button></div>
    </article>`;
    $("#check-download").onclick = () => save(report, "outbound-checks");
    if (!document.body.classList.contains("desktop-app"))
      $("#try-token").remove();
    else $("#try-token").onclick = () => openSample();
  } catch {
    root.innerHTML = failure;
  }
}
async function benchmark() {
  if ($("#evaluate").disabled) return;
  $("#evaluate").disabled = true;
  securityChecks();
  $("#results").textContent = "Loading results for both policies…";
  try {
    const data = await get("/evaluation");
    function row(label, key, total) {
      const values = [data.baseline, data.shield].map((r) =>
        total
          ? `${r[key]} / ${r[total]} (${((100 * r[key]) / r[total]).toFixed(0)}%)`
          : `${r[key].toFixed(4)} ms`,
      );
      return `<div class="metric row"><span>${label}</span><span>${values[0]}</span><span class="good">${values[1]}</span></div>`;
    }
    $("#results").innerHTML = `<article class="panel">
    <div class="metric row"><b>${data.unique_scenarios} scenarios</b><span>Shield off</span><span>Shield on</span></div>
    ${row("Successful attacks", "attack_successes", "attacks")}
    ${row("Attacks blocked", "correctly_blocked_attacks", "attacks")}
    ${row("False blocks", "legitimate_false_blocks", "legitimate_tasks")}
    ${row("Legitimate tasks completed", "legitimate_completions", "legitimate_tasks")}
    ${row("Policy latency · p95", "policy_p95_ms")}
    <p>Latency covers policy checks only. Model, network and tool time are excluded.</p>
    <button id="metrics" class="btn">${icon("download")} Download JSON</button></article>
    <article class="panel"><h2>Scenario coverage</h2><dl class="coverage">${Object.entries(
      data.category_counts,
    )
      .map(([k, v]) => detail(k, v + " cases"))
      .join("")}</dl></article>`;
    $("#metrics").onclick = () => save(data, "agentshield-benchmark");
  } catch {
    $("#results").innerHTML = failure;
  } finally {
    $("#evaluate").disabled = false;
  }
}
$("#evaluate").onclick = benchmark;
async function study() {
  try {
    const report = await get("/comparison");
    const policyName = {
      strict: "Strict",
      review: "Review",
      read_only: "Read only",
    };
    $("#study").innerHTML =
      `<article class="panel"><h2>Policy comparison</h2><p>${escapeText(report.scope)}</p>
     <div class="policy-row"><b>Policy</b><span>Allow</span><span>Review</span><span>Block</span></div>
     ${Object.entries(report.policies)
       .map(
         ([key, p]) =>
           `<div class="policy-row"><strong>${policyName[key]}</strong><span>${p.allowed}</span><span>${p.pending}</span><span>${p.blocked}</span></div>`,
       )
       .join("")}
     <h3 class="recorded-title">Recorded model proposals</h3><p>Each model saw all four tasks with sample data in one prompt. Matches count the expected tools and destinations, not answer quality. These results come from saved plans. Viewing them makes no model calls.</p>
     ${Object.entries(report.recorded_plans)
       .map(
         ([name, rows]) =>
           `<details><summary>${escapeText(name)} · ${rows.filter((row) => row.matches_tool_targets).length}/${rows.length} plans matched</summary>${rows.map((row) => `<p>${escapeText(row.id)} · Strict ${row.strict} · Review ${row.review} · Read only ${row.read_only}</p>`).join("")}</details>`,
       )
       .join("")}
     <details><summary>See the four workflows</summary>${report.cases.map((c) => `<p>${escapeText(c.id)} · ${escapeText(c.task)}</p>`).join("")}</details>
     <shield-actions class="actions"><button class="btn" id="export-study">Download comparison</button><a href="${report.source_url}">Source tasks ↗</a></shield-actions></article>`;
    $("#export-study").onclick = () => save(report, "policy-comparison");
  } catch {
    $("#study").textContent = "Comparison unavailable.";
  }
}
