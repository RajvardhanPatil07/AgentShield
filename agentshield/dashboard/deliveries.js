const deliveryDesk = (() => {
  let key = "", session = 0, timer, poll, searchTimer, state, ops,
    cursor = null, status = "attention", search = "", version = 0,
    changing = false, loading = false, refreshRequired = false,
    rendered = "", auditPage, serverClock = 0, clockStarted = 0;
  const board = $("#delivery-board"), login = $("#delivery-login"), error = $("#delivery-error");
  const enterprise = document.body.hasAttribute("data-delivery-enterprise");
  const controllers = new Set();
  const label = value => String(value).replaceAll("_", " ");
  const statuses = {
    attention: "Needs attention", all: "All statuses", pending: "Pending", unknown: "Unknown",
    sending: "Sending", unreadable: "Unreadable", audit_held: "Audit held", accepted: "Accepted",
    rejected: "Rejected", confirmed: "Confirmed", not_delivered: "Not delivered", denied: "Denied",
    blocked: "Blocked", expired: "Expired", revoked: "Revoked",
  };
  function lock(message = "") {
    session++;
    version++;
    controllers.forEach(controller => controller.abort());
    controllers.clear();
    clearTimeout(timer); clearInterval(poll); clearTimeout(searchTimer);
    key = ""; state = ops = auditPage = undefined;
    cursor = null; status = "attention"; search = "";
    changing = loading = refreshRequired = false;
    rendered = "";
    board.hidden = true; login.hidden = false;
    $("#delivery-key").value = "";
    $("#delivery-search").value = "";
    $("#delivery-status").value = status;
    $("#delivery-state").replaceChildren();
    $("#delivery-list").replaceChildren();
    $("#delivery-range").textContent = "";
    $("#delivery-outcome").textContent = "";
    $("#delivery-audit-warning").textContent = "";
    $("#delivery-audit-next").hidden = true;
    error.textContent = message;
  }
  async function api(path, method = "GET") {
    const epoch = session, controller = new AbortController();
    controllers.add(controller);
    let timeout;
    const deadline = new Promise((_, reject) => {
      timeout = setTimeout(() => {
        reject(new Error("Delivery request timed out. Refresh to verify the last operation."));
        controller.abort();
      }, 12000);
    });
    const request = async () => {
      const response = await fetch("/outbox/" + path, {
        method,
        headers: key ? { Authorization: "Bearer " + key } : {},
        cache: "no-store", redirect: "error", signal: controller.signal,
      });
      if (epoch !== session) throw Object.assign(Error("Queue locked."), { stale: true });
      if (response.status === 401 || response.status === 403) {
        lock("Access expired or denied. Unlock the queue again.");
        throw Object.assign(Error("Access expired or denied. Unlock the queue again."), { stale: true });
      }
      // The timeout spans both response headers and the complete body.
      const data = await response.json();
      if (epoch !== session) throw Object.assign(Error("Queue locked."), { stale: true });
      if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Delivery request failed.", { cause: response.status });
      return data;
    };
    try {
      return await Promise.race([request(), deadline]);
    } catch (e) {
      if (epoch !== session) throw Object.assign(Error("Queue locked."), { stale: true });
      throw e;
    } finally {
      clearTimeout(timeout);
      controllers.delete(controller);
    }
  }
  function report(e) {
    if (e.stale) return;
    error.textContent = e.message || "Refresh to verify the last operation.";
  }
  const now = () => serverClock + (performance.now() - clockStarted) / 1000;
  function applyEligibility() {
    if (!state || !key) return;
    const unavailable = refreshRequired || changing;
    // Pause is a safe, idempotent emergency action even with stale queue data.
    // Resume always requires a successful fresh state read.
    $("#delivery-stop").disabled = changing;
    $("#delivery-stop").textContent = refreshRequired || !state.paused ? "Pause & revoke" : "Resume";
    $("#delivery-status").disabled = changing;
    $("#delivery-search").disabled = changing;
    $("#delivery-prev").disabled = loading || changing || !state.previous_cursor;
    $("#delivery-next").disabled = loading || changing || !state.next_cursor;
    $("#delivery-latest").disabled = loading || changing || !cursor;
    for (const button of board.querySelectorAll("[data-delivery-action]")) {
      const ready = Number(button.dataset.after || 0);
      button.disabled = unavailable || button.dataset.blocked === "true" || ready > now();
    }
    for (const node of board.querySelectorAll("[data-reconcile-after]")) {
      const remaining = Math.max(0, Math.ceil(Number(node.dataset.reconcileAfter) - now()));
      node.textContent = remaining ? `Reconciliation available in ${remaining}s. Check the provider records first.` : "Reconciliation available. Check the provider records first.";
    }
    for (const node of board.querySelectorAll("[data-delivery-expires]")) {
      const remaining = Math.max(0, Math.ceil(Number(node.dataset.deliveryExpires) - now()));
      node.textContent = remaining ? `Review expires in ${Math.floor(remaining / 60)}m ${remaining % 60}s.` : "Review window closed. Refresh for the latest status.";
      if (!remaining) node.closest("article")?.querySelectorAll("[data-delivery-action='approve'], [data-delivery-action='recover']").forEach(button => button.disabled = true);
    }
  }
  function draw() {
    const counts = state.status_counts;
    const attention = ["pending", "unknown", "sending", "unreadable", "audit_held"].reduce((sum, name) => sum + (counts[name] || 0), 0);
    const summary = [
      ["Tenant", state.tenant], ["Reviewer", state.operator],
      ["Reserved today", state.used + " / " + state.limit], ["Live delivery", state.paused ? "Paused" : "Enabled"],
      ["Pending reviews", counts.pending || 0], ["Unknown outcomes", counts.unknown || 0],
      ["Sending", counts.sending || 0], ["Unreadable", counts.unreadable || 0],
      ["Audit holds", counts.audit_held || 0], ["All requests", state.total],
      ["Storage", state.storage_available === false ? "Key unavailable" : "Available"],
    ];
    if (enterprise) {
      summary.push(["Audit readiness", ops ? (ops.audit_ready ? "Ready" : "Not ready · check collector") : "Not verified"]);
      summary.push(["Audit backlog", ops ? (ops.audit_pending ?? "Unknown") : "Unknown"]);
    }
    const summaryMarkup = summary.map(([k, v]) => `<span>${k}<strong>${escapeText(v)}</strong></span>`).join("");
    if ($("#delivery-state").innerHTML !== summaryMarkup) $("#delivery-state").innerHTML = summaryMarkup;
    const range = state.filtered_total ? `${state.offset + 1}–${state.offset + state.requests.length} of ${state.filtered_total}` : "No matching requests";
    if ($("#delivery-range").textContent !== range) $("#delivery-range").textContent = range;
    $("#delivery-prev").disabled = loading || changing || !state.previous_cursor;
    $("#delivery-next").disabled = loading || changing || !state.next_cursor;
    $("#delivery-latest").disabled = loading || changing || !cursor;
    $("#delivery-latest").textContent = state.new_count ? `Latest (${state.new_count} new)` : "Latest";
    $("#delivery-stop").textContent = state.paused ? "Resume" : "Pause & revoke";
    for (const option of $("#delivery-status").options) {
      const count = option.value === "attention" ? attention : option.value === "all" ? state.total : (counts[option.value] || 0);
      option.textContent = `${statuses[option.value]} (${count})`;
    }
    const signature = JSON.stringify([state.requests, state.target, state.kind, state.paused, state.operator, state.used >= state.limit, state.storage_available]);
    if (signature === rendered) { applyEligibility(); return; }
    rendered = signature;
    const list = $("#delivery-list");
    const active = list.contains(document.activeElement) ? document.activeElement : null;
    const focusedId = active?.closest("[data-request-id]")?.dataset.requestId;
    const focusedAction = active?.dataset.deliveryAction;
    list.innerHTML = `<article class="panel"><h2>Approved ${escapeText(state.kind)} destination</h2><code>${escapeText(state.target)}</code></article>`;
    if (!state.requests.length) list.insertAdjacentHTML("beforeend", "<p>No matching proposals. Change the status or request ID filter.</p>");
    for (const r of state.requests) {
      const card = document.createElement("article");
      card.className = "panel"; card.dataset.requestId = r.id;
      card.innerHTML = `<div class="bar"><strong>${escapeText(r.agent)}</strong><b>${escapeText(label(r.status))}</b></div><small>${new Date(r.created * 1000).toLocaleString()} · ${escapeText(r.id)}</small>`;
      if (r.status === "pending" && typeof r.message === "string") {
        const text = document.createElement("pre"); text.textContent = r.message; card.append(text);
        card.insertAdjacentHTML("beforeend", `<p>To ${escapeText(state.target)} · expires ${new Date(r.expires * 1000).toLocaleTimeString()}</p><small data-delivery-expires="${r.expires}"></small>`);
      } else if (r.status === "unknown") {
        card.insertAdjacentHTML("beforeend", r.reconcile_after ? `<small data-reconcile-after="${r.reconcile_after}"></small>` : "<p>Reservation timestamp unavailable. Contact the service administrator before reconciling.</p>");
      } else if (r.status === "sending") {
        card.insertAdjacentHTML("beforeend", "<p>A send has been reserved. Wait for the outcome; do not approve again.</p>");
      } else if (r.status === "unreadable") {
        card.insertAdjacentHTML("beforeend", "<p>Stored message cannot be validated. No delivery is permitted. Restore the original key and recover for a fresh review, or deny and erase the encrypted message.</p>");
      } else if (r.status === "audit_held") {
        card.insertAdjacentHTML("beforeend", "<p>No provider call was made. Once the audit collector recovers, submit a new request for independent approval.</p>");
      } else if (r.status === "blocked") {
        card.insertAdjacentHTML("beforeend", `<p>${escapeText(label(r.rule))}</p>`);
      }
      const actions = document.createElement("div"); actions.className = "actions";
      const choices = r.status === "pending" && typeof r.message === "string" ? [["approve", "Approve & send"], ["deny", "Deny"]]
        : r.status === "unknown" ? [["confirmed", "Confirm delivery"], ["not_delivered", "Mark undelivered"]]
        : r.status === "unreadable" ? [["recover", "Recover for fresh review"], ["deny", "Deny & erase"]] : [];
      for (const [verb, caption] of choices) {
        const button = document.createElement("button");
        button.className = "btn" + (verb === "approve" ? " primary" : "");
        button.textContent = caption; button.dataset.deliveryAction = verb;
        const blocked = r.agent === state.operator || (verb === "approve" && (state.paused || state.used >= state.limit || state.storage_available === false))
          || (verb === "recover" && (state.paused || !r.recoverable || state.storage_available === false))
          || (r.status === "unknown" && !r.reconcile_after);
        button.dataset.blocked = String(blocked);
        if (r.status === "unknown" && r.reconcile_after) button.dataset.after = r.reconcile_after;
        button.onclick = () => {
          if (button.disabled || changing) return;
          const prompt = verb === "approve" ? "Send this exact message to " + state.target + " now?"
            : r.status === "unknown" ? "Have you verified the provider records? " + caption + " for " + r.id + "?"
            : caption + " for " + r.id + "?";
          if (confirm(prompt)) mutate("requests/" + r.id + "/" + verb);
        };
        actions.append(button);
      }
      if (r.agent === state.operator && choices.length) card.insertAdjacentHTML("beforeend", "<small>An independent reviewer is required.</small>");
      card.append(actions); list.append(card);
    }
    if (focusedId && focusedAction) [...list.querySelectorAll("[data-delivery-action]")].find(button => button.dataset.deliveryAction === focusedAction && button.closest("[data-request-id]")?.dataset.requestId === focusedId)?.focus({ preventScroll: true });
    applyEligibility();
  }
  async function refresh({ preserveError = false } = {}) {
    if (!key) return;
    const epoch = session, currentVersion = ++version;
    loading = true;
    const params = new URLSearchParams({ status, q: search, limit: "25", ...(cursor ? { cursor } : {}) });
    try {
      const next = await api("requests/page?" + params);
      let nextOps;
      if (enterprise) {
        try { nextOps = await api("ops"); }
        catch (e) { if (e.stale) throw e; }
      }
      if (epoch !== session || currentVersion !== version) return;
      state = next; ops = nextOps;
      if (cursor) cursor = next.cursor;
      serverClock = next.server_time; clockStarted = performance.now();
      refreshRequired = false;
      if (!preserveError) error.textContent = "";
      login.hidden = true; board.hidden = false;
      loading = false;
      draw();
    } catch (e) {
      if (epoch !== session || currentVersion !== version) return;
      refreshRequired = true;
      applyEligibility();
      throw e;
    } finally {
      if (epoch === session && currentVersion === version) loading = false;
    }
  }
  async function mutate(path) {
    if (changing || (refreshRequired && path !== "control/pause") || !key) return;
    const epoch = session;
    changing = true; version++; loading = false; applyEligibility();
    $("#delivery-outcome").textContent = "";
    let acknowledged = false;
    try {
      const result = await api(path, "POST");
      acknowledged = true;
      const id = result.id || (path.startsWith("requests/") ? path.split("/")[1] : "");
      const outcome = {
        accepted: "Provider accepted the request (not proof of delivery).",
        rejected: "Provider rejected the request.",
        unknown: "Delivery outcome unknown. Check provider records; do not resend.",
        audit_held: "Audit hold: no provider call was made. A new request is required after the collector recovers.",
        confirmed: "Marked confirmed after provider verification.",
        not_delivered: "Marked undelivered after provider verification.",
        denied: "Request denied.",
        pending: "Recovered for a fresh independent review. No send was made.",
      }[result.status];
      $("#delivery-outcome").textContent = id ? `${id} · ${outcome || label(result.status)}`
        : result.paused ? "Agent paused; pending requests revoked." : "Live delivery resumed.";
      await refresh();
    } catch (e) {
      if (epoch !== session || e.stale) return;
      refreshRequired = true;
      const guidance = acknowledged ? "The operation response was received, but the queue refresh failed."
        : e.cause ? e.message : "Outcome not confirmed. Refresh and verify before taking another action; never resend automatically.";
      // Read back the current status after any conflict or ambiguous response.
      try { await refresh({ preserveError: true }); }
      catch { /* stale controls stay disabled until a successful read */ }
      if (!acknowledged && epoch === session && !refreshRequired && path.startsWith("requests/")) {
        // The default attention filter intentionally hides terminal outcomes.
        // Recover the exact request's recorded status with a metadata search.
        const ident = path.split("/")[1];
        try {
          const found = await api("requests/page?" + new URLSearchParams({ status: "all", q: ident, limit: "1" }));
          const record = found.requests.find(r => r.id === ident);
          if (record && epoch === session) {
            const caveat = record.status === "accepted" ? " (provider accepted; not proof of delivery)"
              : record.status === "unknown" ? " (verify provider records; do not resend)" : "";
            $("#delivery-outcome").textContent = `${ident} · Latest recorded status: ${label(record.status)}${caveat}.`;
          }
        } catch { /* never guess a status if this lookup also fails */ }
      }
      if (epoch === session) error.textContent = guidance + (refreshRequired ? " Queue refresh failed; actions remain locked." : " Current queue status has been refreshed.");
    } finally {
      if (epoch === session) { changing = false; applyEligibility(); }
    }
  }
  login.onsubmit = async (e) => {
    e.preventDefault();
    const candidate = $("#delivery-key").value.trim();
    lock(); key = candidate;
    const epoch = session;
    timer = setTimeout(lock, 300000);
    try {
      await refresh();
      if (epoch !== session) return;
      poll = setInterval(() => {
        if (!loading && !changing && !document.hidden) refresh({ preserveError: true }).catch(report);
      }, 4000);
    } catch (e) { if (epoch === session) lock(e.message || "Delivery queue unavailable."); }
  };
  $("#delivery-lock").onclick = () => lock();
  $("#delivery-refresh").onclick = () => { if (!changing) refresh().catch(report); };
  function latest() { cursor = null; refresh().catch(report); }
  $("#delivery-status").onchange = e => { status = e.target.value; latest(); };
  $("#delivery-search").oninput = e => {
    clearTimeout(searchTimer);
    const query = e.target.value.trim();
    searchTimer = setTimeout(() => {
      if (!/^[0-9a-f-]{0,36}$/i.test(query)) { error.textContent = "Search by request ID (hex digits and hyphens)."; return; }
      search = query; latest();
    }, 250);
  };
  $("#delivery-prev").onclick = () => { if (state?.previous_cursor && !loading && !changing) { cursor = state.previous_cursor; refresh().catch(report); } };
  $("#delivery-next").onclick = () => { if (state?.next_cursor && !loading && !changing) { cursor = state.next_cursor; refresh().catch(report); } };
  $("#delivery-latest").onclick = () => { if (!changing) latest(); };
  function auditNotice(data, prior = 0, originalTotal = data.snapshot_total ?? data.retained_total, previouslyChanged = false) {
    const returned = prior + (data.returned ?? data.events.length);
    const expected = originalTotal;
    const coverageChanged = previouslyChanged || (data.snapshot_total != null && expected != null && data.snapshot_total !== expected);
    auditPage = data.next_before != null ? { anchor: data.anchor, before: data.next_before, returned, expected, coverageChanged } : undefined;
    $("#delivery-audit-next").hidden = !auditPage;
    $("#delivery-audit-warning").textContent = auditPage
      ? `Partial audit export: ${returned} of ${expected} retained events at the export anchor. Download the next page to continue.${coverageChanged ? " Retention changed during this export; coverage may be incomplete." : ""}`
      : data.truncated || coverageChanged || (expected != null && returned !== expected)
        ? `Audit export ended with ${returned} of ${expected} retained events. Coverage changed or is incomplete; do not treat this export as complete.`
        : `Downloaded ${returned} retained audit event(s). Historical records may have been removed by retention.`;
  }
  $("#delivery-audit").onclick = async () => {
    try { const data = await api("audit"); save(data, "delivery-audit"); auditNotice(data); }
    catch (e) { report(e); }
  };
  $("#delivery-audit-next").onclick = async () => {
    if (!auditPage) return;
    const next = auditPage;
    $("#delivery-audit-next").disabled = true;
    try {
      const data = await api("audit/page?" + new URLSearchParams({ limit: "1000", anchor: next.anchor, before: next.before }));
      save(data, `delivery-audit-before-${next.before}`); auditNotice(data, next.returned, next.expected, next.coverageChanged);
    } catch (e) { report(e); }
    finally { $("#delivery-audit-next").disabled = false; }
  };
  $("#delivery-stop").onclick = () => {
    if (changing || !state || !key) return;
    const resume = !refreshRequired && state.paused;
    if (confirm(resume ? "Resume live delivery?" : "Revoke all pending deliveries? Reserved sends may still complete.")) mutate("control/" + (resume ? "resume" : "pause"));
  };
  setInterval(applyEligibility, 1000);
  window.addEventListener("pagehide", () => lock());
  async function route(page) {
    lock();
    if (page !== "deliveries") return;
    login.hidden = true;
    try {
      const enabled = await api("enabled");
      $("#delivery-setup").hidden = enabled.enabled;
      login.hidden = !enabled.enabled;
    } catch (e) { if (!e.stale) error.textContent = "Delivery service unavailable."; }
  }
  return { route };
})();
