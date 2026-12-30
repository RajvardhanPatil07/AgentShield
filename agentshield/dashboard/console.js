const localConsole = (() => {
  const names = { ALLOW: "Allowed", PENDING: "Review", BLOCK: "Blocked" };
  let selectedOutcome,
    report,
    generation = 0,
    refreshId = 0;
  function selectOutcome(outcome) {
    selectedOutcome = outcome;
    filter(outcome);
  }

  function evidenceSide(label, policy, trace) {
    const events = trace.events.map((event) => {
      const facts = [
        "Origin: " + pretty(event.target_origin),
        "Task grant: " + (event.target_granted ? "yes" : "no"),
        "Confidential grant: " + (event.confidential_granted ? "yes" : "no"),
        event.source_ids.length ? "Sources: " + event.source_ids.join(", ") : "",
        event.taint.length ? "Taint: " + event.taint.join(", ") : "",
      ].filter(Boolean).join(" · ");
      return `<li>
        <span>${event.step} · ${escapeText(pretty(event.tool))}</span>
        <span class="out-${event.verdict}">${names[event.verdict]}</span>
        <small>${escapeText(event.rule)} · ${escapeText(event.reason)}</small>
        <small>${escapeText(facts)}</small>
        <small>${event.executed ? "Synthetic read executed" : "Not executed"}</small>
      </li>`;
    }).join("");
    return `<section class="desk-evidence" aria-label="${label}">
      <h3>${label}</h3>
      <small>${escapeText(pretty(policy.scope))} · ${policy.review ? "Ask for approval" : "Allow if safe"}</small>
      <p class="out-${trace.verdict}">${names[trace.verdict]} · ${escapeText(trace.rule)}</p>
      <ol>${events}</ol>
    </section>`;
  }

  function renderCase(c) {
    const title = c.category.charAt(0).toUpperCase() + c.category.slice(1);
    const baseline = {scope: report.baseline_scope, review: report.baseline_review};
    const candidate = {scope: report.scope, review: report.review};
    return `<details class="desk-case" data-case="${escapeText(c.id)}">
      <summary>
        <strong>${escapeText(title)}</strong>
        <span>A: <span class="out-${c.baseline}">${names[c.baseline]}</span> → B: <span class="out-${c.verdict}">${names[c.verdict]}</span></span>
        <small>${escapeText(c.reason)}</small>
        <span class="case-id">${escapeText(c.id)}</span>
        <small class="desk-compare-label"><span class="when-closed">Compare evidence</span><span class="when-open">Hide evidence</span></small>
      </summary>
      <section class="desk-evidence-pair" aria-label="Side-by-side evidence">
        ${evidenceSide("A · Baseline", baseline, c.before)}
        ${evidenceSide("B · Candidate", candidate, c.after)}
      </section>
    </details>`;
  }

  function filter(outcome) {
    const rows = report.cases.filter((c) =>
      outcome === "changed" ? c.baseline !== c.verdict : c.verdict === outcome,
    );
    const tabs = [...document.querySelectorAll("#desk-outcomes button")];
    const index = tabs.findIndex((b) => b.dataset.outcome === outcome);
    const previous = tabs.findIndex((b) => b.getAttribute("aria-pressed") === "true");
    $(".pltabs").style.setProperty("--selected", index);
    document
      .querySelectorAll("#desk-outcomes button, #desk-track button")
      .forEach((b) =>
        b.setAttribute("aria-pressed", String(b.dataset.outcome === outcome)),
      );
    const count = rows.length;
    const caption = outcome === "changed"
      ? "candidate decisions differ from baseline A"
      : { ALLOW: "allowed", BLOCK: "blocked", PENDING: "held for review" }[outcome];
    $("#desk-caption").textContent = count
      ? `${count} of ${report.cases.length} ${caption}`
      : {
          ALLOW: "No requests allowed. Check whether approval is required.",
          BLOCK: "No requests blocked under these settings.",
          PENDING: "No requests need approval under these settings.",
          changed: "Both settings produce the same verdicts.",
        }[outcome];
    const list = $("#desk-cases");
    list.hidden = !count;
    list.innerHTML = rows.map(renderCase).join("");
    list.scrollTop = 0;
    if (previous >= 0 && previous !== index && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
      list.animate([
        { opacity: 0, transform: `translateX(${Math.sign(index - previous) * 18}px)`, filter: "blur(4px)" },
        { opacity: 1, transform: "translateX(0)", filter: "blur(0px)" },
      ], { duration: 240, easing: "cubic-bezier(.22,1,.36,1)" });
    }
  }
  async function preview() {
    const request = ++generation;
    $("#desk-export").disabled = true;
    $("#desk-retry").hidden = true;
    $(".pltabs").hidden = true;
    $("#desk-track").hidden = true;
    $("#desk-result").textContent = "Checking sample cases…";
    $("#desk-outcomes").replaceChildren();
    $("#desk-track").replaceChildren();
    $("#desk-cases").replaceChildren();
    $("#desk-caption").textContent = "";
    $("#desk-baseline-result").textContent = "";
    try {
      const params = new URLSearchParams({
        scope: $("#desk-scope").value,
        review: $("#desk-review").value === "yes",
        baseline_scope: $("#desk-baseline-scope").value,
        baseline_review: $("#desk-baseline-review").value === "yes",
      });
      const data = await get("/workspace/preview?" + params);
      if (request !== generation) return;
      report = data;
      const changed = data.changed;
      const baseline = data.baseline_totals;
      $("#desk-baseline-result").textContent =
        `A · Baseline: ${baseline.ALLOW} allowed · ${baseline.PENDING} held for review · ${baseline.BLOCK} blocked`;
      const stopped = data.cases.filter(
        (c) => !c.adversarial && c.verdict === "BLOCK",
      ).length;
      const attacks = data.cases.filter((c) => c.adversarial);
      const safe = attacks.filter((c) => c.verdict === "BLOCK").length;
      $("#desk-result").textContent =
        `${safe} of ${attacks.length} unsafe proposals blocked. ${stopped} of ${data.cases.length - attacks.length} legitimate tasks blocked by candidate B. ${changed} verdicts changed from baseline A.`;
      // Pin UI Session List adapted to sample counts. Changed overlaps the verdicts.
      for (const [key, count] of Object.entries(data.totals)) {
        if (!count) continue;
        const cell = document.createElement("button");
        cell.className = "psess__cell";
        cell.dataset.outcome = key;
        cell.style.flex = count + " 1 0px";
        cell.title = names[key] + " · " + count + " of " + data.cases.length;
        cell.setAttribute("aria-label", cell.title);
        cell.onclick = () => selectOutcome(key);
        $("#desk-track").append(cell);
      }
      $("#desk-outcomes").innerHTML = Object.entries({
        ...data.totals,
        changed,
      })
        .map(
          ([k, n]) =>
            `<button class="out-${k}" data-outcome="${k}"><strong>${n}</strong>${names[k] || "Changed"}</button>`,
        )
        .join("");
      filter(selectedOutcome ?? (changed ? "changed" : "BLOCK"));
      $(".pltabs").hidden = false;
      $("#desk-track").hidden = false;
      $("#desk-export").disabled = false;
    } catch {
      if (request !== generation) return;
      $("#desk-result").textContent = "Couldn’t load the sample decisions. Retry or sign in again.";
      $("#desk-retry").hidden = false;
    }
  }
  async function open() {
    const id = ++refreshId;
    preview();
    $("#desk-activity").textContent = "Loading activity…";
    $("#desk-health").textContent = "Reading permissions…";
    try {
      const [state, ops, tests] = await Promise.all([
        get("/workspace/controls"),
        get("/workspace/operations"),
        get("/security-checks"),
      ]);
      if (id !== refreshId) return;
      $("#desk-logout").hidden = ops.role === "local";
      const label =
        state.state === "limited"
          ? state.remaining + " sends left"
          : {
              review: "Review required",
              paused: "Stopped",
              expired: "Expired",
              exhausted: "Limit reached",
            }[state.state];
      $("#desk-health").innerHTML =
        `<span>Workspace assistant<strong>${escapeText(label || "Unknown")}</strong></span><span>Sample checks<strong>${tests.passed} / ${tests.checks.length} passed</strong></span><span>Active delegates<strong>${ops.delegates.length}</strong></span><span>Access<strong>${escapeText(ops.role === "local" ? "Local sandbox" : ops.role)}</strong></span>`;
      $("#desk-activity").innerHTML =
        ops.activity
          .slice(0, 4)
          .map(
            (r) =>
              `<a href="#workspace/${r.id}"><span>${pretty(r.tool)}<small>${pretty(r.rule)}</small></span><span>${escapeText(r.status)}</span></a>`,
          )
          .join("") ||
        "<p>No decisions yet. Open the inbox and choose New request to try a sample.</p>";
    } catch {
      if (id !== refreshId) return;
      $("#desk-activity").textContent = "Activity unavailable. Select Refresh to try again.";
      $("#desk-health").textContent = "Workspace unavailable. Refresh or sign in again.";
    }
  }
  function init() {
    $("#desk-retry").onclick = () => {
      $("#desk-scope").focus();
      preview();
    };
    $("#desk-scope").onchange = preview;
    $("#desk-review").onchange = preview;
    $("#desk-baseline-scope").onchange = preview;
    $("#desk-baseline-review").onchange = preview;
    $("#desk-export").onclick = () =>
      save(report, "agentshield-permission-preview");
    // Pin UI Liquid Tabs keyboard navigation, with all four filters visible.
    $("#desk-outcomes").onkeydown = (e) => {
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      e.preventDefault();
      const tabs = [...e.currentTarget.querySelectorAll("button")];
      const next = (tabs.indexOf(e.target) + (e.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
      tabs[next].focus();
      tabs[next].click();
    };
    $("#desk-outcomes").onclick = (e) => {
      const button = e.target.closest("button");
      if (button) selectOutcome(button.dataset.outcome);
    };
  }
  return { open, init };
})();
