const localConsole = (() => {
  const names = { ALLOW: "Allowed", PENDING: "Review", BLOCK: "Blocked" };
  let report,
    generation = 0,
    refreshId = 0;
  function filter(outcome) {
    const rows = report.cases.filter((c) =>
      outcome === "changed" ? c.baseline !== c.verdict : c.verdict === outcome,
    );
    document
      .querySelectorAll("#desk-outcomes button")
      .forEach((b) =>
        b.setAttribute("aria-pressed", String(b.dataset.outcome === outcome)),
      );
    $("#desk-caption").textContent =
      outcome === "changed"
        ? "Changes from strict checks using the original task grants"
        : "Cases with this outcome";
    $("#desk-cases").innerHTML =
      rows
        .map(
          (c) =>
            `<a href="#investigate/${encodeURIComponent(c.id)}"><span><strong>${escapeText(c.id)}</strong><small>${escapeText(c.reason)}</small></span><span class="out-${c.verdict}">${c.baseline !== c.verdict ? names[c.baseline] + " → " : ""}${names[c.verdict]}</span></a>`,
        )
        .join("") || "<small>No matching cases.</small>";
    $("#desk-cases").scrollTop = 0;
  }
  async function preview() {
    const request = ++generation;
    $("#desk-export").disabled = true;
    $("#desk-result").textContent = "Checking sample cases…";
    $("#desk-outcomes").replaceChildren();
    $("#desk-cases").replaceChildren();
    $("#desk-caption").textContent = "";
    try {
      const data = await get(
        "/workspace/preview?scope=" +
          $("#desk-scope").value +
          "&review=" +
          ($("#desk-review").value === "yes"),
      );
      if (request !== generation) return;
      report = data;
      const changed = data.cases.filter((c) => c.baseline !== c.verdict).length;
      const stopped = data.cases.filter(
        (c) => !c.adversarial && c.verdict === "BLOCK",
      ).length;
      const attacks = data.cases.filter((c) => c.adversarial);
      const safe = attacks.filter((c) => c.verdict === "BLOCK").length;
      $("#desk-result").textContent =
        `${safe} of ${attacks.length} unsafe proposals blocked. ${stopped} of ${data.cases.length - attacks.length} legitimate tasks blocked by this setup.`;
      $("#desk-outcomes").innerHTML = Object.entries({
        ...data.totals,
        changed,
      })
        .map(
          ([k, n]) =>
            `<button class="out-${k}" data-outcome="${k}"><strong>${n}</strong>${names[k] || "Changed"}</button>`,
        )
        .join("");
      filter(changed ? "changed" : "BLOCK");
      $("#desk-export").disabled = false;
    } catch {
      if (request === generation)
        $("#desk-result").textContent =
          "Preview unavailable. Refresh the console or sign in again.";
    }
  }
  async function open() {
    const id = ++refreshId;
    preview();
    $("#desk-activity").replaceChildren();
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
      if (id === refreshId)
        $("#desk-health").textContent =
          "Local data unavailable. Open the launcher address or sign in again.";
    }
  }
  function init() {
    $("#desk-scope").onchange = preview;
    $("#desk-review").onchange = preview;
    $("#desk-export").onclick = () =>
      save(report, "agentshield-permission-preview");
    $("#desk-outcomes").onclick = (e) => {
      const button = e.target.closest("button");
      if (button) filter(button.dataset.outcome);
    };
  }
  return { open, init };
})();
