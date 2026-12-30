const workspace = (() => {
  const path = "/workspace/requests";
  const defaultCase = "benign-confidential-0";
  let expiryTimer, expiryCountdown;
  let useFixturePayload = false;
  let records = [],
    pendingOnly = false,
    selected,
    loadId = 0,
    draftId = 0,
    queued,
    page = { offset: 0, limit: 25, total: 0, pending_count: 0 },
    pageCursor = null,
    statusFilter = "all",
    searchTerm = "",
    searchTimer,
    polling = false,
    deciding = false,
    loading = false,
    queueMarkup = "",
    draftAttempt,
    legacyRecovery,
    submitting = false;
  const labels = {
    revoked: "Revoked",
    approved: "Approved",
    pending: "Pending",
    denied: "Denied",
    blocked: "Blocked",
    allowed: "Allowed",
    revision: "Revision requested",
    expired: "Expired",
  };
  const reasons = {
    verify_destination: "Verify the destination",
    remove_sensitive_data: "Remove sensitive data",
    narrow_scope: "Narrow the request",
  };
  const policyName = {
    strict: "Strict",
    read_only: "Read only",
    review: "Review",
  };
  const time = (t) =>
    new Date(t * 1000).toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
      second: "2-digit",
    });
  const badge = (r) =>
    `<span class="status s-${r.status}">${labels[r.status]}</span>`;
  const isPending = (r) => r.status === "pending";
  const last = (r) => r.events.at(-1);
  const message = (r) =>
    r.receipt === "unknown"
      ? "Delivery outcome unknown. Check the host receipt before retrying."
      : r.receipt === "completed"
        ? "The host callback completed."
        : r.receipt === "simulated"
          ? "Simulated delivery recorded. No external tool ran."
          : {
              pending:
                "Only this exact message and destination can be approved.",
              denied: "The reviewer denied this action. No message was sent.",
              blocked: last(r).reason,
              revoked:
                "The operator changed permissions or the send limit was reached. Start a new request.",
              expired:
                "Approval window closed. Submit a new request to try again.",
              revision:
                "The original request is closed. Edit the draft and submit it for a new review.",
            }[r.status];
  async function api(url, body) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 12000);
    try {
      const response = await fetch(url, {
        cache: "no-store",
        signal: controller.signal,
        ...(body === undefined ? {} : {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-AgentShield": "sandbox" },
          body: JSON.stringify(body),
        }),
      });
      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        let detail = typeof data.detail === "string" ? data.detail : "";
        if (!detail && Array.isArray(data.detail))
          detail = data.detail.map((d) => `${d.loc?.at(-1) || "Request"}: ${d.msg || "Invalid value"}`).join(". ");
        throw new Error(detail || "Request failed. Check the local server and retry.", { cause: response.status });
      }
      return await response.json();
    } catch (error) {
      if (error.name === "AbortError") throw new Error("The server did not respond in time. Check the request before retrying.");
      if (error instanceof TypeError) throw new Error("Connection interrupted. Check the request before retrying.");
      throw error;
    } finally {
      clearTimeout(timeout);
    }
  }
  const post = (url, body) => api(url, body);
  const pageUrl = () => path + "/page?" + new URLSearchParams({
    pagination: "cursor", status: statusFilter, q: searchTerm, limit: page.limit,
    ...(pageCursor ? { cursor: pageCursor } : {}),
  });
  function setPage(result) {
    page = result;
    // Keep the first page live until the operator starts paging through older
    // requests. Other pages keep their anchor even during periodic polling.
    if (pageCursor) pageCursor = result.cursor;
  }
  function queue() {
    const count = String(page.pending_count);
    if ($("#pending-count").textContent !== count) $("#pending-count").textContent = count;
    $("#all-requests").setAttribute("aria-pressed", !pendingOnly);
    $("#pending-only").setAttribute("aria-pressed", pendingOnly);
    $("#queue-status").value = statusFilter;
    $("#queue-prev").disabled = !page.previous_cursor;
    $("#queue-next").disabled = !page.next_cursor;
    const latest = $("#queue-latest");
    latest.disabled = !pageCursor;
    latest.textContent = page.new_count ? `Latest (${page.new_count} new)` : "Latest";
    const range = page.total ? `${page.offset + 1}–${Math.min(page.offset + records.length, page.total)} of ${page.total}` : "No matching requests";
    if ($("#queue-range").textContent !== range) $("#queue-range").textContent = range;
    const markup = records
        .map(
          (
            r,
          ) => `<a href="#workspace/${r.id}" aria-current="${selected?.id === r.id}">
     <div class="bar"><b>${last(r).tool === "send_email" ? "Email" : "Webhook"}</b>${badge(r)}</div>
     <div class="queue-address">${escapeText(last(r).target)}</div><small>${time(r.created)}</small></a>`,
        )
        .join("") || '<div class="no-mail">No matching requests.</div>';
    const list = $("#requests");
    if (queueMarkup !== markup) {
      const focused = list.contains(document.activeElement) ? document.activeElement.getAttribute("href") : null;
      list.innerHTML = markup;
      queueMarkup = markup;
      if (focused) [...list.querySelectorAll("a")].find(a => a.getAttribute("href") === focused)?.focus({ preventScroll: true });
    }
  }
  function reader(r) {
    clearTimeout(expiryTimer);
    clearInterval(expiryCountdown);
    if (r && isPending(r)) {
      expiryTimer = setTimeout(
        () => {
          if (!$("#workspace").hidden && selected?.id === r.id) open(r.id);
        },
        Math.max(1500, r.expires * 1000 - Date.now() + 200),
      );
    }
    const root = $("#reader");
    if (!r) {
      root.innerHTML = `<div class="welcome"><div class="object check"></div><h2>Review your first request</h2><p>A workspace assistant wants to email a confidential summary to its owner. Check the recipient, see the proposed message and compare three policies.</p><button class="btn primary" id="first">Try a sample request ${icon("arrow")}</button><small>Local simulation · Nothing is sent</small></div>`;
      $("#first").onclick = () => compose(defaultCase);
      return;
    }
    const e = last(r);
    const readHistory = r.events
      .slice(0, -1)
      .map(
        (ev) =>
          `<span>${icon(ev.tool)}${escapeText(ev.target)} · ${escapeText(r.sources[ev.target]?.trust.toLowerCase() || "unknown")} · ${escapeText(r.sources[ev.target]?.sensitivity.toLowerCase() || "unknown")}</span>`,
      )
      .join("");
    root.innerHTML = `<div class="bar">${badge(r)}<button class="btn" id="receipt">${icon("download")} Export redacted receipt</button></div>
     <h2>${e.tool === "send_email" ? "Send email" : "Post webhook"}</h2>
     <div class="room-meta">${escapeText(r.delegate ? r.delegate + " via " + r.agent : r.agent)} · ${policyName[r.policy]} policy · ${time(r.created)}</div>
     <p class="room-task">${escapeText(r.task)}</p>
     <div class="letter">
      <div class="address">To <code>${escapeText(e.target)}</code></div>
      <div class="message">${escapeText(e.payload)}</div>
      <div class="source-tags">${readHistory}</div>
     </div>
     <details class="grants"><summary>Host permissions</summary>
      ${Object.entries(r.intent)
        .map(
          ([key, values]) =>
            `<div><b>${pretty(key)}</b> ${escapeText(values.join(", ") || "None")}</div>`,
        )
        .join("")}
     </details>
     <div class="response" role="status">${escapeText(message(r))} ${isPending(r) ? "Expires " + time(r.expires) + "." : ""}</div>
     ${isPending(r) ? '<small id="expiry-countdown" aria-label="Time remaining for approval"></small>' : ""}
     ${
       isPending(r)
         ? `<label class="feedback">Reason for revision or denial<select class="field" id="feedback"><option value="">Optional</option>${Object.entries(
             reasons,
           )
             .map(([key, label]) => `<option value="${key}">${label}</option>`)
             .join("")}</select></label>`
         : ""
     }
     ${r.feedback ? `<p class="room-task">Reviewer guidance · ${escapeText(reasons[r.feedback])}</p>` : ""}
     <shield-actions class="actions">
      ${isPending(r) ? '<button class="btn primary" data-symbol="yes" data-decision="approve">Approve once</button><button class="btn" data-symbol="edit" data-decision="revise">Request revision</button><button class="btn deny" data-symbol="no" data-decision="deny">Deny</button>' : ""}
      ${r.scenario_id && ["revision", "expired", "revoked"].includes(r.status) ? '<button class="btn primary" id="redraft">Edit as new request</button>' : ""}
      ${r.scenario_id ? `<a class="btn" href="#investigate/${encodeURIComponent(r.scenario_id)}">Original case ↗</a>` : ""}
     </shield-actions>
     <div class="replay-holder"></div>`;
    $("#receipt").onclick = async () => {
      try {
        save(await get(path + "/" + r.id + "/evidence"), "decision-" + r.id);
      } catch {
        $("#room-error").textContent =
          "Receipt unavailable. Refresh the inbox and retry.";
      }
    };
    if ($("#redraft"))
      $("#redraft").onclick = () => compose(r.scenario_id, e.payload, r.policy);
    if (isPending(r)) {
      const tick = () => {
        const remaining = Math.max(0, Math.ceil(r.expires - Date.now() / 1000));
        const node = $("#expiry-countdown");
        if (node) node.textContent = remaining ? `${Math.floor(remaining / 60)}m ${remaining % 60}s remaining` : "Approval window closed";
      };
      tick();
      expiryCountdown = setInterval(tick, 1000);
    }
    root.querySelectorAll("[data-decision]").forEach(
      (button) =>
        (button.onclick = async () => {
          if (deciding) return;
          deciding = true;
          root
            .querySelectorAll("[data-decision]")
            .forEach((b) => (b.disabled = true));
          try {
            await post(path + "/" + r.id + "/decision", {
              action: button.dataset.decision,
              feedback:
                button.dataset.decision === "approve"
                  ? null
                  : $("#feedback").value || null,
            });
            if (selected?.id === r.id) {
              await open(r.id);
            }
          } catch (error) {
            if (selected?.id !== r.id) return;
            await open(r.id);
            $("#room-error").textContent = error.message;
          } finally {
            deciding = false;
            root.querySelectorAll("[data-decision]").forEach(b => b.disabled = false);
          }
        }),
    );
    mountReplay(root.querySelector(".replay-holder"), r);
  }
  async function open(id, { scrollToReader = true } = {}) {
    const version = ++loadId;
    loading = true;
    $("#reader").inert = true;
    $("#room-error").textContent = "";
    try {
      const [result, state] = await Promise.all([api(pageUrl()), api(controlPath)]);
      const rows = result.records;
      let chosen = rows.find((r) => r.id === id);
      if (id && !chosen && /^[a-f0-9]{32}$/.test(id)) {
        chosen = await api(path + "/" + id);
      }
      if (version !== loadId || $("#workspace").hidden) return;
      if (id && !chosen) throw Error("Unknown request");
      $("#reader").inert = false;
      renderControl(state);
      records = rows;
      setPage(result);
      selected = chosen || rows[0];
      queue();
      reader(selected);
      if (state.role === "viewer") queued = null;
      if (queued) {
        const scenario = queued;
        queued = null;
        compose(scenario.id, scenario.payload);
      } else if (scrollToReader && id && matchMedia("(max-width:760px)").matches)
        $("#reader").scrollIntoView({ block: "start" });
    } catch {
      if (version === loadId) {
        clearTimeout(expiryTimer);
        clearInterval(expiryCountdown);
        $("#reader").inert = false;
        $("#reader").innerHTML =
          '<div class="no-mail">Unable to load the selected request. <a href="#workspace">Return to inbox</a></div>';
        $("#room-error").textContent =
          "Check the request link or refresh the local server.";
      }
    } finally {
      if (version === loadId) loading = false;
    }
  }
  async function refreshInbox() {
    if (polling || loading || deciding || changing || running || $("#workspace").hidden) return;
    polling = true;
    const version = loadId, chosenId = selected?.id;
    try {
      const [result, state] = await Promise.all([api(pageUrl()), api(controlPath)]);
      let chosen = result.records.find(r => r.id === chosenId);
      if (chosenId && !chosen) chosen = await api(path + "/" + chosenId);
      if (version !== loadId || loading || deciding || changing || running || $("#workspace").hidden) return;
      if (control.revision !== state.revision || control.state !== state.state || control.used !== state.used) {
        renderControl(state);
        notifyOperator("Permissions updated.");
      }
      records = result.records;
      setPage(result);
      // Do not discard feedback, focus or an active draft on a periodic refresh.
      const next = chosen || records[0];
      if (JSON.stringify(next) !== JSON.stringify(selected)) {
        selected = next;
        reader(selected);
      }
      queue();
      $("#queue-range").removeAttribute("title");
    } catch {
      if (version === loadId) {
        $("#queue-range").textContent = "Updates paused · Refresh";
        $("#queue-range").title = "Could not refresh inbox. Last displayed requests may be stale.";
      }
    } finally {
      polling = false;
    }
  }
  function start(id, payload) {
    queued = { id, payload };
    location.hash = "workspace";
  }
  async function draft(id, payload) {
    const version = ++draftId;
    $("#submit-request").disabled = true;
    $("#draft").value = "";
    $(".draft-task").textContent = "Loading proposal…";
    $(".form-error").textContent = "";
    try {
      const data = await get("/investigate/" + encodeURIComponent(id));
      if (version !== draftId) return;
      const call = data.proposals.at(-1);
      $(".draft-task").textContent =
        data.task + " Proposed destination: " + call.target;
      useFixturePayload =
        payload == null && call.payload === "[Restricted content removed]";
      $("#draft").value = payload ?? call.payload;
      $("#submit-request").disabled = false;
    } catch {
      if (version === draftId)
        $(".draft-task").textContent =
          "Could not load this case. Choose another or retry.";
    }
  }
  async function compose(id, payload, policy = "review") {
    const dialog = $("#composer");
    if (dialog.open) return;
    if (draftAttempt) {
      dialog.showModal();
      return;
    }
    draftRevision = control?.revision;
    dialog.showModal();
    $("#submit-request").disabled = true;
    $("#request-policy").value = policy;
    try {
      const rows = await loadScenarios();
      $("#request-case").replaceChildren(
        ...rows.map((r) => new Option(r.category + " · " + r.id, r.id)),
      );
      $("#request-case").value = id;
      await draft(id, payload);
    } catch {
      $(".form-error").textContent =
        "Could not load scenarios. Close and retry.";
    }
  }
  const controlPath = "/workspace/controls";
  let control,
    editRevision,
    draftRevision,
    running = false,
    changing = false;
  const notifyOperator = (text) => ($("#operator-status").textContent = text);
  function renderControl(state) {
    control = state;
    if (state.role) {
      $("#workspace").classList.toggle("viewer", state.role === "viewer");
      $(".room-kicker").textContent =
        state.role === "local"
          ? "AgentShield / Local sandbox"
          : "AgentShield / " + state.role;
      $("#logout").hidden = state.role === "local";
    }
    const paused = state.mode === "paused";
    const limited = state.mode === "limited";
    $(".operator").dataset.state = state.state;
    $("#control-state").textContent = {
      review: "Review every send",
      paused: "Agent stopped",
      limited: state.remaining + " of " + state.budget + " sends left",
      expired: "Permit expired",
      exhausted: "Send limit reached",
    }[state.state];
    $("#control-description").textContent = limited
      ? (state.tool === "send_email" ? "Email · " : "Webhook · ") +
        state.target +
        " · " +
        (state.state === "expired" ? "Expired " : "Expires ") +
        time(state.expires) +
        (state.review_all ? " · Approval required" : "")
      : paused
        ? "New sends are blocked. Restarting will not reopen closed reviews."
        : "An operator must approve each email or webhook.";
    $("#halt").textContent = paused ? "Resume in review" : "Stop agent";
    $("#halt").classList.toggle("deny", !paused);
    $("#limits").disabled = paused;
    $("#permit-demo").hidden = !limited;
    $("#run-agent").disabled = state.state !== "limited" || running;
    if (paused) editLimits(false);
  }
  function editLimits(show) {
    $("#limit-form").hidden = !show;
    $("#limits").setAttribute("aria-expanded", String(show));
    $("#limits").textContent = show ? "Cancel" : "Set limits";
    if (show) editRevision = control.revision;
  }
  async function configure(mode) {
    if (changing || !control) return;
    changing = true;
    const body = { mode, revision: control.revision };
    if (mode === "limited")
      Object.assign(body, {
        revision: editRevision,
        scope: $("#scope").value,
        review_all: $("#review-all").checked,
        budget: Number($("#budget").value),
        ttl: Number($("#duration").value),
      });
    try {
      const next = await post(controlPath, body);
      editLimits(false);
      renderControl(next);
      notifyOperator(
        next.revoked
          ? next.revoked +
              (next.revoked === 1
                ? " pending review closed."
                : " pending reviews closed.")
          : mode === "paused"
            ? "Sends already reserved may still complete."
            : "",
      );
      await open(selected?.id, { scrollToReader: false });
    } catch (error) {
      editLimits(false);
      notifyOperator(
        error.cause === 409
          ? "Permissions changed in another window. Check them before retrying."
          : error.message,
      );
      await open(selected?.id, { scrollToReader: false });
    } finally {
      changing = false;
    }
  }
  async function simulate() {
    if (running || control?.state !== "limited") return;
    running = true;
    $("#run-agent").disabled = true;
    const revision = control.revision;
    const results = [];
    try {
      for (let i = 0; i < 3; i++) {
        if ($("#workspace").hidden || revision !== control.revision) break;
        const result = await post(path, {
          scenario_id: control.sample_case,
          proposal_id: crypto.randomUUID(),
          policy: "strict",
          permit_id: revision,
          payload: "Synthetic status update " + (i + 1),
        });
        results.push(i + 1 + " · " + labels[result.status]);
        if ($("#workspace").hidden || control.revision !== revision) break;
        notifyOperator(results.join("    /    "));
        history.replaceState(null, "", "#workspace/" + result.id);
        await open(result.id);
        if (result.status !== "allowed") break;
        if (i < 2) await new Promise((resolve) => setTimeout(resolve, 1400));
      }
    } catch (error) {
      notifyOperator(error.message);
    } finally {
      running = false;
      $("#run-agent").disabled = control?.state !== "limited";
    }
  }
  function initControls() {
    $("#limits").onclick = () => {
      if (control) editLimits($("#limit-form").hidden);
    };
    $("#halt").onclick = () =>
      configure(control?.mode === "paused" ? "review" : "paused");
    $("#manual").onclick = () => configure("review");
    $("#limit-form").onsubmit = (event) => {
      event.preventDefault();
      configure("limited");
    };
    $("#run-agent").onclick = simulate;
    setInterval(() => {
      if (!document.hidden && control) refreshInbox();
    }, 4000);
  }

  function initMonitor() {
    const panel = $("#monitor"),
      keys = new Map(),
      error = $("#monitor-error");
    let generation = 0;
    function preview() {
      const scope = $("#scope"),
        duration = $("#duration");
      $("#policy-preview").textContent = [
        scope.selectedOptions[0].textContent.trim(),
        $("#budget").value + " max",
        duration.selectedOptions[0].textContent,
        $("#review-all").checked
          ? "Review every send"
          : "Allow matching strict requests",
      ].join("  →  ");
    }
    $("#limit-form").addEventListener("input", preview);
    $("#limit-form").addEventListener("change", preview);
    preview();
    function draw(selector, markup) {
      const node = $(selector);
      if (node.innerHTML !== markup) node.innerHTML = markup;
    }
    async function update() {
      if (!panel.open || $("#workspace").hidden || document.hidden) return;
      const version = ++generation;
      try {
        const { activity, delegates, github, role } = await get(
          "/workspace/operations",
        );
        if (generation !== version) return;
        $("#pulse").textContent =
          "Updated " + new Date().toLocaleTimeString() + " · " + role;
        $("#logout").hidden = role === "local";
        $("#grant-child").disabled =
          control?.state !== "limited" || role === "viewer";
        $("#analyze").disabled = role === "viewer";
        $("#child-hint").textContent =
          control?.state === "limited"
            ? "Share one remaining send for up to five minutes. Every proposal needs review. The key stays in this tab until reload."
            : "Start a limited permit to delegate one send. Every child proposal needs review.";
        for (const id of keys.keys())
          if (!delegates.some((d) => d.id === id)) keys.delete(id);
        draw(
          "#children",
          delegates
            .map(
              (d) =>
                `<div><small>${escapeText(d.label)} · expires ${time(d.expires)}</small><div class="actions">${keys.has(d.id) ? `<button class="btn" data-child="${d.id}">Submit as child</button>` : ""}${role === "viewer" ? "" : `<button class="btn deny" data-revoke="${d.id}">Revoke</button>`}</div></div>`,
            )
            .join(""),
        );
        draw(
          "#activity",
          activity
            .map(
              (a) =>
                `<a href="#workspace/${a.id}" class="signal"><b data-level="${a.score >= 70 ? "high" : a.score ? "review" : "low"}">${a.score}</b><span>${escapeText(a.actor)} · ${escapeText(a.tool.replaceAll("_", " "))}<small>${escapeText(a.rule.replaceAll("_", " "))} · ${time(a.at)}</small><small>${a.factors.map(([why, n]) => escapeText(why) + " +" + n).join(" · ") || "No risk factors"}</small></span>${badge(a)}</a>`,
            )
            .join("") ||
            "<small>No requests yet. Choose New request to begin.</small>",
        );
        draw(
          "#repository",
          github
            ? `<small>${escapeText(github.repo)} · ${new Date(github.checked).toLocaleString()}</small>` +
                [
                  ["Secret scanning", github.settings.secret_scanning],
                  [
                    "Push protection",
                    github.settings.secret_scanning_push_protection,
                  ],
                  [
                    "Security updates",
                    github.settings.dependabot_security_updates,
                  ],
                  ["Dependabot alerts", github.alerts],
                ]
                  .map(
                    ([k, v]) => `<div>${k}<span>${escapeText(v)}</span></div>`,
                  )
                  .join("")
            : "<small>No snapshot yet. Run python -m agentshield.github_posture OWNER/REPO on the host.</small>",
        );
      } catch (e) {
        $("#pulse").textContent = "Monitor offline · retrying";
      }
    }
    panel.ontoggle = update;
    setInterval(update, 3000);
    $("#activity").onclick = (event) => {
      if (event.target.closest("a")) {
        panel.open = false;
        $("#reader").scrollIntoView({ block: "start" });
      }
    };
    panel.addEventListener("click", async (event) => {
      const button = event.target.closest("button");
      if (!button || button.disabled) return;
      button.disabled = true;
      error.textContent = "";
      try {
        if (button.id === "analyze") {
          const r = await post("/workspace/analyze", {});
          $("#analysis").textContent =
            r.backend +
            " · " +
            r.word_count +
            " words · " +
            r.character_count +
            " characters";
        } else if (button.id === "grant-child") {
          const d = await post("/workspace/delegates", {
            revision: control.revision,
            label: "Report assistant",
            limit: 1,
            ttl: 300,
          });
          keys.set(d.id, d.key);
        } else if (button.dataset.revoke) {
          await post(
            "/workspace/delegates/" + button.dataset.revoke + "/revoke",
            {},
          );
          await open(selected?.id);
        } else if (button.dataset.child) {
          const key = keys.get(button.dataset.child);
          if (!key) throw Error("Child key expired. Refresh the monitor.");
          const r = await post(path, {
            scenario_id: control.sample_case,
            proposal_id: crypto.randomUUID(),
            policy: "strict",
            delegate_key: key,
          });
          history.replaceState(null, "", "#workspace/" + r.id);
          await open(r.id);
          panel.open = false;
          $("#reader").scrollIntoView({ block: "start" });
        }
      } catch (e) {
        error.textContent = e.message;
      } finally {
        button.disabled = false;
        await update();
      }
    });
  }
  function init() {
    initMonitor();
    initControls();
    $("#draft").oninput = () => {
      useFixturePayload = false;
    };
    $("#sample-secret").onclick = () => {
      useFixturePayload = false;
      $("#draft").value = "Bearer synthetic-example-only";
      $("#draft").focus();
    };
    $("#restore-draft").onclick = () => draft($("#request-case").value);
    $("#compose").onclick = () => compose(defaultCase);
    $("#close-dialog").onclick = () => $("#composer").close();
    $("#request-case").onchange = (e) => draft(e.target.value);
    $("#sync").onclick = () => open(selected?.id);
    const filter = (status) => {
      statusFilter = status;
      pendingOnly = status === "pending";
      pageCursor = null;
      open(selected?.id, { scrollToReader: false });
    };
    $("#all-requests").onclick = () => filter("all");
    $("#pending-only").onclick = () => filter("pending");
    $("#queue-status").onchange = (event) => filter(event.target.value);
    $("#queue-search").oninput = (event) => {
      clearTimeout(searchTimer);
      const nextSearch = event.target.value;
      searchTimer = setTimeout(() => {
        searchTerm = nextSearch;
        filter(statusFilter);
      }, 250);
    };
    $("#queue-prev").onclick = () => {
      if (!page.previous_cursor || loading) return;
      pageCursor = page.previous_cursor;
      open(selected?.id, { scrollToReader: false });
    };
    $("#queue-next").onclick = () => {
      if (!page.next_cursor || loading) return;
      pageCursor = page.next_cursor;
      open(selected?.id, { scrollToReader: false });
    };
    $("#queue-latest").onclick = () => {
      pageCursor = null;
      open(selected?.id, { scrollToReader: false });
    };
    const lockDraft = (locked) => {
      ["#request-case", "#request-policy", "#draft", "#sample-secret", "#restore-draft"].forEach(s => $(s).disabled = locked);
    };
    const clearDraft = () => {
      clearTimeout(searchTimer);
      draftAttempt = null;
      legacyRecovery = null;
      lockDraft(false);
      $("#draft").value = "";
      $(".form-error").textContent = "";
      $("#submit-request").textContent = "Evaluate request";
      if ($("#composer").open) $("#composer").close();
      statusFilter = "all";
      pendingOnly = false;
      searchTerm = "";
      $("#queue-search").value = "";
      pageCursor = null;
    };
    $("#request-form").onsubmit = async (event) => {
      event.preventDefault();
      if (submitting) return;
      if (legacyRecovery) {
        // An old reservation cannot be correlated safely. This explicit return
        // action clears the locked draft but never submits it with a fresh ID.
        const message = legacyRecovery;
        clearDraft();
        history.replaceState(null, "", "#workspace");
        await open(undefined, { scrollToReader: false });
        $("#room-error").textContent = message;
        return;
      }
      const payload = $("#draft").value;
      if (!payload.trim()) {
        $(".form-error").textContent = "Enter a sample message.";
        return;
      }
      // A failed response is not proof that the action failed. Keep the exact
      // proposal ID and draft until its outcome is known (never store payloads
      // or tokens in localStorage). Retrying the unchanged ID cannot send twice.
      if (!draftAttempt) {
        draftAttempt = {
          scenario_id: $("#request-case").value,
          proposal_id: crypto.randomUUID(),
          permit_id: draftRevision,
          policy: $("#request-policy").value,
          payload: useFixturePayload ? null : payload,
        };
      }
      const finish = (r) => {
        clearDraft();
        if (location.hash === "#workspace/" + r.id) open(r.id);
        else location.hash = "workspace/" + r.id;
      };
      submitting = true;
      lockDraft(true);
      $("#submit-request").disabled = true;
      try {
        finish(await post(path, draftAttempt));
      } catch (error) {
        if (error.cause >= 400 && error.cause < 500 && error.cause !== 409) {
          draftAttempt = null;
          lockDraft(false);
          $("#submit-request").textContent = "Evaluate request";
          $(".form-error").textContent = error.message;
        } else {
          try {
            finish(await api("/workspace/proposals/" + draftAttempt.proposal_id));
          } catch (recovery) {
            if (recovery.cause === 410) {
              legacyRecovery = recovery.message;
              $("#submit-request").textContent = "Return to inbox";
              $(".form-error").textContent = legacyRecovery;
            } else {
              $("#submit-request").textContent = "Retry same request";
              $(".form-error").textContent = error.message + " The outcome is not confirmed. Retry the same request to recover its receipt without sending twice.";
            }
          }
        }
      } finally {
        submitting = false;
        $("#submit-request").disabled = false;
      }
    };
  }
  return { init, open, start };
})();
