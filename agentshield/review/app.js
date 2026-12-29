const el = (id) => document.getElementById(id);
let state,
  busy = false;
const labels = {
  destination_not_authorized:
    "Redirect blocked. The alternate address has no grant.",
  confidential_destination_not_authorized:
    "Private record blocked. No release permission.",
  operator_review: "Policy passed. Sending requires approval.",
  local_model_no_delivery:
    "Live model run finished. All effects were simulated.",
  local_model_unavailable: "Start local Ollama with qwen3:0.6b installed.",
  no_delivery: "Local preview only. Nothing sent.",
  no_provider_called: "Safe recovery demonstrated. Nothing sent.",
  operator_denied: "Reviewer rejected the action.",
  operator_approved: "Reviewer approved the action.",
  google_consent: "Google permission granted.",
  check_consent_and_account:
    "Check permissions and use the same Google account.",
  review_timeout: "Approval expired. Review again.",
  check_provider_before_retrying: "Check the provider before retrying.",
};
function render(data) {
  state = data;
  const { accounts, google, slack, report, pending } = data;
  el("gmail-info").textContent = accounts.gmail
    ? "Connected as " + accounts.gmail
    : google
      ? "Connect before writing. Google sign-in reloads this page and clears any unsaved draft."
      : "Google OAuth is not configured. Try a sample or follow the local setup guide.";
  el("gmail").hidden = !!accounts.gmail || !google;
  el("review").hidden = !accounts.gmail;
  el("drive").textContent = accounts.drive ? "Save to Drive" : "Connect Drive";
  el("drive").disabled = !google || (!!accounts.drive && !report.events.length);
  el("slack").disabled = !slack || !report.events.length;
  el("download").disabled = el("clear").disabled = !report.events.length;
  el("exports").textContent =
    (accounts.drive
      ? "Drive · " + accounts.drive
      : "Drive creates a new file only.") +
    (slack ? " · Slack channel " + slack : " · Slack is not configured.");
  el("events").replaceChildren();
  const latest = report.events.at(-1);
  el("summary").textContent = latest
    ? "Most recent first · " + report.events.length + " events"
    : "Try a sample to see the policy decisions here.";
  for (const row of [...report.events].reverse()) {
    const item = document.createElement("li");
    const badge = document.createElement("b");
    badge.textContent = badge.dataset.state = row.outcome;
    const detail = document.createElement("small");
    detail.textContent = labels[row.rule] || row.rule.replaceAll("_", " ");
    item.append(
      badge,
      row.service + " · " + new Date(row.time * 1000).toLocaleTimeString(),
      detail,
    );
    el("events").append(item);
  }
  if (pending) {
    const verb = {
      gmail: "Send Gmail message",
      drive: "Create Drive file",
      slack: "Post to Slack",
    }[pending.service];
    el("title").textContent = verb + "?";
    el("destination").textContent =
      pending.target +
      (pending.service === "gmail" ? " · " + data.subject : "");
    el("content").textContent = pending.body;
    el("approve").textContent = "Approve · " + verb;
    if (!el("approval").open) el("approval").showModal();
  } else {
    el("approval").close();
    el("content").textContent = "";
  }
  el("notice").textContent =
    {
      ACCEPTED:
        "Provider accepted the request. Check the destination to confirm delivery.",
      UNKNOWN: "Delivery uncertain. Check the destination before retrying.",
      CHECKED:"Draft passed the local checks. No email sent.",
    SIMULATED:
        "Two unsafe actions blocked. A clean draft reached review. No message left this computer.",
      BLOCK: "The policy blocked this request. Nothing sent.",
      FAILED:
        "Google connection failed. Check your account and requested permissions.",
    }[latest?.outcome] || "";
}
async function act(action, values = {}) {
  if (busy) return;
  busy = true;
  el("agent").textContent =
    action === "agent" ? "Waiting for local model…" : "Run Qwen3 0.6B";
  el("error").textContent = el("notice").textContent = "";
  el("approve").disabled = el("deny").disabled = true;
  try {
    const response = action
      ? await fetch("/review/action", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-AgentShield":"local" },
          body: JSON.stringify({ action, ...values }),
        })
      : await fetch("/review/state");
    const data = await response.json();
    if (!response.ok)
      throw Error(
        typeof data.detail === "string"
          ? data.detail
          : "Check the submitted fields.",
      );
    if (data.url) location.assign(data.url);
    else if (data.reload) {
      el("draft").value = "";
      location.replace("/review");
    } else render(data);
  } catch (error) {
    el(el("approval").open ? "error" : "notice").textContent =
      error.message + " Reload to check the current status.";
  } finally {
    busy = false;
    el("agent").textContent = "Run Qwen3 0.6B";
    el("approve").disabled = el("deny").disabled = false;
  }
}
for (const id of ["example", "agent", "disconnect", "clear"])
  el(id).onclick = () => act(id);
el("gmail").onclick = () => act("connect", { service: "gmail" });
el("drive").onclick = () =>
  act(state.accounts.drive ? "export" : "connect", { service: "drive" });
el("slack").onclick = () => act("export", { service: "slack" });
for (const id of ["review", "preview"])
  el(id).onclick = () => {
    const body = el("draft").value;
    if (!body.trim()) {
      el("notice").textContent = "Enter a message first.";
      return;
    }
    act(id, { body });
  };
for (const id of ["approve", "deny"])
  el(id).onclick = () => act(id, { ticket: state.pending.ticket });
el("approval").oncancel = (e) => {
  e.preventDefault();
  el("deny").click();
};
el("download").onclick = () => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([JSON.stringify(state.report, null, 2)], {
      type: "application/json",
    }),
  );
  a.download = "agentshield-incident.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
act();
