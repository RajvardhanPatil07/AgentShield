const workspace = (() => {
  const path = "/workspace/requests";
  const defaultCase = "benign-confidential-0";
  let expiryTimer;
  let useFixturePayload = false;
  let records = [],
    pendingOnly = false,
    selected,
    loadId = 0,
    draftId = 0,
    queued;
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
  async function post(url, body) {
    const response = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-AgentShield": "sandbox",
      },
      body: JSON.stringify(body),
    });
    if (response.status === 409)
      throw new Error(
        "Request unavailable, expired or changed. Submit a new request.",
        { cause: 409 },
      );
    if (!response.ok)
      throw Error("Request failed. Refresh and check the local server.");
    return response.json();
  }
  function queue() {
    const pending = records.filter(isPending);
    $("#pending-count").textContent = pending.length;
    $("#all-requests").setAttribute("aria-pressed", !pendingOnly);
    $("#pending-only").setAttribute("aria-pressed", pendingOnly);
    const list = pendingOnly ? pending : records;
    $("#requests").innerHTML =
      list
        .map(
          (
            r,
          ) => `<a href="#workspace/${r.id}" aria-current="${selected?.id === r.id}">
     <div class="bar"><b>${last(r).tool === "send_email" ? "Email" : "Webhook"}</b>${badge(r)}</div>
     <div class="queue-address">${escapeText(last(r).target)}</div><small>${time(r.created)}</small></a>`,
        )
        .join("") || '<div class="no-mail">No requests here yet.</div>';
  }
  function reader(r) {
    clearTimeout(expiryTimer);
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
    root.querySelectorAll("[data-decision]").forEach(
      (button) =>
        (button.onclick = async () => {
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
              pendingOnly = false;
              await open(r.id);
            }
          } catch (error) {
            if (selected?.id !== r.id) return;
            if (error.cause === 409) await open(r.id);
            else
              root
                .querySelectorAll("[data-decision]")
                .forEach((b) => (b.disabled = false));
            $("#room-error").textContent = error.message;
          }
        }),
    );
    mountReplay(root.querySelector(".replay-holder"), r);
  }
  async function open(id, { scrollToReader = true } = {}) {
    const version = ++loadId;
    $("#reader").inert = true;
    $("#room-error").textContent = "";
    try {
      const [rows, state] = await Promise.all([get(path), get(controlPath)]);
      let chosen = rows.find((r) => r.id === id);
      if (id && !chosen && /^[a-f0-9]{32}$/.test(id)) {
        chosen = await get(path + "/" + id);
        rows.unshift(chosen);
      }
      if (version !== loadId || $("#workspace").hidden) return;
      if (id && !chosen) throw Error("Unknown request");
      $("#reader").inert = false;
      renderControl(state);
      records = rows;
      selected = chosen || rows[0];
      if (selected && !isPending(selected)) pendingOnly = false;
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
        $("#reader").inert = false;
        $("#reader").innerHTML =
          '<div class="no-mail">Unable to load the selected request. <a href="#workspace">Return to inbox</a></div>';
        $("#room-error").textContent =
          "Check the request link or refresh the local server.";
      }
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
    setInterval(async () => {
      if (
        document.hidden ||
        $("#workspace").hidden ||
        changing ||
        running ||
        !control
      )
        return;
      const version = loadId;
      try {
        const latest = await get(controlPath);
        if (version !== loadId || changing || running || $("#workspace").hidden)
          return;
        if (
          control.revision !== latest.revision ||
          control.state !== latest.state ||
          control.used !== latest.used
        ) {
          notifyOperator("Permissions updated.");
          await open(selected?.id, { scrollToReader: false });
        }
      } catch {
        notifyOperator("Cannot verify permissions. Refresh the inbox.");
      }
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
    $("#all-requests").onclick = () => {
      pendingOnly = false;
      queue();
    };
    $("#pending-only").onclick = () => {
      pendingOnly = true;
      queue();
    };
    $("#request-form").onsubmit = async (event) => {
      event.preventDefault();
      const payload = $("#draft").value;
      if (!payload.trim()) {
        $(".form-error").textContent = "Enter a sample message.";
        return;
      }
      $("#submit-request").disabled = true;
      try {
        const r = await post(path, {
          scenario_id: $("#request-case").value,
          proposal_id: crypto.randomUUID(),
          permit_id: draftRevision,
          policy: $("#request-policy").value,
          payload: useFixturePayload ? null : payload,
        });
        $("#draft").value = "";
        $("#composer").close();
        pendingOnly = false;
        location.hash = "workspace/" + r.id;
      } catch (error) {
        $(".form-error").textContent = error.message;
        $("#submit-request").disabled = false;
      }
    };
  }
  return { init, open, start };
})();
