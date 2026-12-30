const el = (id) => document.getElementById(id);
let state, busy = false, stale = true, sessionInvalid = false, pollTimer;
const labels = {
  destination_not_authorized: "Redirect blocked. The alternate address has no grant.",
  confidential_destination_not_authorized: "Private record blocked. No release permission.",
  operator_review: "Policy passed. Sending requires approval.",
  local_model_no_delivery: "Live model run finished. All effects were simulated.",
  local_model_unavailable: "Start local Ollama with qwen3:0.6b installed.",
  no_delivery: "Local preview only. Nothing sent.",
  no_provider_called: "Safe recovery demonstrated. Nothing sent.",
  operator_denied: "Reviewer rejected the action.",
  operator_approved: "Reviewer approved the action.",
  google_consent: "Google permission granted.",
  check_consent_and_account: "Check permissions and use the same Google account.",
  review_timeout: "Approval expired. Review again.",
  session_expiring: "Session was about to expire. No provider request was made; reconnect before another review.",
  check_provider_before_retrying: "Check the provider before retrying.",
  operator_acknowledged_uncertainty: "Operator acknowledged the uncertain outcome. Delivery was not verified by AgentShield.",
};
const deliveryLabels = {
  PENDING: "Awaiting independent review. Nothing sent.",
  SENDING: "Approved; waiting for provider response. Do not submit again.",
  ACCEPTED: "Provider accepted the request. This is not proof of delivery.",
  UNKNOWN: "Delivery outcome uncertain. Check the destination before starting another external review.",
  ACKNOWLEDGED_UNKNOWN: "Uncertain outcome acknowledged. AgentShield has not confirmed delivery.",
  DENIED: "Review rejected. No provider request was made.",
  EXPIRED: "Approval expired. No provider request was made.",
  BLOCKED: "Account or destination changed. No provider request was made.",
};
function applyControls() {
  const locked = busy || stale || !state || state.busy || state.delivery?.status === "SENDING";
  const unresolved = state?.delivery?.status === "UNKNOWN";
  for (const id of ["example", "agent", "disconnect", "clear", "gmail", "drive", "slack", "review", "preview", "approve", "deny", "acknowledge-delivery", "download"])
    el(id).disabled = locked;
  if (!locked) {
    const { google, slack, accounts, report, pending } = state;
    el("gmail").disabled = !google || !!accounts.gmail;
    el("drive").disabled = !google || (!!accounts.drive && (!report.events.length || unresolved));
    el("slack").disabled = !slack || !report.events.length || unresolved;
    el("review").disabled = !accounts.gmail || unresolved;
    el("download").disabled = el("clear").disabled = !report.events.length;
    el("approve").disabled = el("deny").disabled = !pending;
    el("acknowledge-delivery").disabled = !unresolved;
  }
  el("refresh-state").disabled = el("refresh-review").disabled = busy || sessionInvalid;
}
function render(data) {
  state = data;
  stale = false;
  sessionInvalid = false;
  const { accounts, google, slack, report, pending, delivery } = data;
  el("gmail-info").textContent = accounts.gmail
    ? "Connected as " + accounts.gmail
    : google
      ? "Connect before writing. Google sign-in reloads this page and clears any unsaved draft."
      : "Google OAuth is not configured. Try a sample or follow the local setup guide.";
  el("gmail").hidden = !!accounts.gmail || !google;
  el("review").hidden = !accounts.gmail;
  el("drive").textContent = accounts.drive ? "Save to Drive" : "Connect Drive";
  el("exports").textContent =
    (accounts.drive ? "Drive · " + accounts.drive : "Drive creates a new file only.") +
    (slack ? " · Slack channel " + slack : " · Slack is not configured.");
  el("events").replaceChildren();
  const latest = report.events.at(-1);
  const retained = report.retained_events ?? report.events.length;
  const total = report.total_events ?? retained;
  const omitted = report.omitted_events ?? 0;
  el("summary").textContent = total
    ? `Most recent first · ${retained} retained of ${total} decisions${omitted ? ` · ${omitted} earlier decisions omitted from this report.` : ""}`
    : "Try a sample to see the policy decisions here.";
  for (const row of [...report.events].reverse()) {
    const item = document.createElement("li");
    const badge = document.createElement("b");
    badge.textContent = badge.dataset.state = row.outcome;
    const detail = document.createElement("small");
    detail.textContent = labels[row.rule] || row.rule.replaceAll("_", " ");
    item.append(badge, row.service + " · " + new Date(row.time * 1000).toLocaleTimeString(), detail);
    el("events").append(item);
  }
  if (pending) {
    const verb = { gmail: "Send Gmail message", drive: "Create Drive file", slack: "Post to Slack" }[pending.service];
    el("title").textContent = verb + "?";
    el("destination").textContent = pending.target + (pending.service === "gmail" ? " · " + data.subject : "");
    el("content").textContent = pending.body;
    el("approve").textContent = "Approve · " + verb;
    if (!el("approval").open) el("approval").showModal();
  } else {
    if (el("approval").open) el("approval").close();
    el("content").textContent = "";
    el("error").textContent = "";
  }
  el("receipt-panel").hidden = !delivery;
  el("delivery-receipt").textContent = delivery
    ? `${delivery.service} · Receipt ${delivery.id} · ${delivery.status}. ${deliveryLabels[delivery.status] || "Check the status before acting."}`
    : "";
  el("acknowledge-delivery").hidden = delivery?.status !== "UNKNOWN";
  el("notice").textContent = ({
    CHECKED: "Draft passed the local checks. No email sent.",
    SIMULATED: "Two unsafe actions blocked. A clean draft reached review. No message left this computer.",
    BLOCK: "The policy blocked this request. Nothing sent.",
    FAILED: "Google connection failed. Check your account and requested permissions.",
  })[latest?.outcome] || (data.busy ? "An operation is in progress. Checking its status…" : "");
  applyControls();
}
async function request(path, values) {
  const controller = new AbortController();
  let timer;
  const deadline = new Promise((_, reject) => {
    timer = setTimeout(() => {
      reject(Error("The request timed out before its outcome was confirmed."));
      controller.abort();
    }, 10000);
  });
  const read = async () => {
    const response = await fetch(path, {
      cache: "no-store", redirect: "error", signal: controller.signal,
      ...(values === undefined ? {} : {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-AgentShield": "local" },
        body: JSON.stringify(values),
      }),
    });
    if (response.status === 401 || response.status === 403)
      throw new Error("Session unavailable or access denied. Reload after checking any uncertain provider outcome.", { cause: response.status });
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Check the submitted fields.", { cause: response.status });
    return data;
  };
  try { return await Promise.race([read(), deadline]); }
  finally { clearTimeout(timer); }
}
function showError(message) {
  const target = el("approval").open ? "error" : "request-error";
  el(target).textContent = message;
}
function clearErrors() { el("error").textContent = el("request-error").textContent = ""; }
function handleUnavailable(error) {
  stale = true;
  if (error.cause === 401 || error.cause === 403) {
    sessionInvalid = true;
    state = undefined;
    if (el("approval").open) el("approval").close();
    el("content").textContent = el("destination").textContent = "";
    el("gmail-info").textContent = "Session unavailable.";
    el("events").replaceChildren();
    el("receipt-panel").hidden = true;
    el("delivery-receipt").textContent = "";
  }
  showError(error.message + (sessionInvalid ? " Do not retry an uncertain delivery without checking the provider." : " Actions are locked until a fresh status check succeeds."));
}
function schedulePoll() {
  clearTimeout(pollTimer);
  if (!sessionInvalid && (state?.busy || state?.delivery?.status === "SENDING")) {
    pollTimer = setTimeout(() => act(), 2000);
  }
}
async function act(action, values = {}) {
  if (busy || (action && (stale || !state || state.busy || state.delivery?.status === "SENDING"))) return;
  clearTimeout(pollTimer);
  busy = true;
  el("agent").textContent = action === "agent" ? "Waiting for local model…" : "Run Qwen3 0.6B";
  clearErrors();
  applyControls();
  try {
    const data = action ? await request("/review/action", { action, ...values }) : await request("/review/state");
    if (data.url) location.assign(data.url);
    else if (data.reload) {
      el("draft").value = "";
      location.replace("/review");
    } else render(data);
  } catch (error) {
    if (!action || error.cause === 401 || error.cause === 403) handleUnavailable(error);
    else {
      // No POST is retried automatically. A readback may find a consumed ticket,
      // an in-flight send, or a terminal receipt even when the response was lost.
      stale = true;
      applyControls();
      try {
        const fresh = await request("/review/state");
        render(fresh);
        showError(error.message + " Current server status refreshed; no action was retried.");
      } catch (readError) { handleUnavailable(readError); }
    }
  } finally {
    busy = false;
    el("agent").textContent = "Run Qwen3 0.6B";
    applyControls();
    schedulePoll();
  }
}
for (const id of ["example", "agent", "clear"]) el(id).onclick = () => act(id);
el("disconnect").onclick = () => {
  if (state?.delivery?.status !== "UNKNOWN" || confirm("End this session and discard its uncertain receipt? Check the provider before trying another delivery.")) act("disconnect");
};
el("refresh-state").onclick = el("refresh-review").onclick = () => act();
el("acknowledge-delivery").onclick = () => {
  if (state?.delivery?.status === "UNKNOWN" && confirm("Have you checked the provider? This only acknowledges the uncertain receipt; it does not confirm delivery or send again.")) {
    act("acknowledge", { receipt: state.delivery.id });
  }
};
el("gmail").onclick = () => act("connect", { service: "gmail" });
el("drive").onclick = () => act(state.accounts.drive ? "export" : "connect", { service: "drive" });
el("slack").onclick = () => act("export", { service: "slack" });
for (const id of ["review", "preview"]) el(id).onclick = () => {
  const body = el("draft").value;
  if (!body.trim()) { el("notice").textContent = "Enter a message first."; return; }
  act(id, { body });
};
for (const id of ["approve", "deny"]) el(id).onclick = () => {
  if (state?.pending) act(id, { ticket: state.pending.ticket });
};
el("approval").oncancel = (e) => { e.preventDefault(); if (!el("deny").disabled) el("deny").click(); };
el("download").onclick = () => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(state.report, null, 2)], { type: "application/json" }));
  a.download = "agentshield-incident.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
applyControls();
act();
