const deliveryDesk = (() => {
  let key = "",
    session = 0,
    timer,
    paused = false;
  const board = $("#delivery-board"),
    login = $("#delivery-login"),
    error = $("#delivery-error");
  function lock() {
    session++;
    clearTimeout(timer);
    key = "";
    board.hidden = true;
    login.hidden = false;
    $("#delivery-key").value = "";
    $("#delivery-state").replaceChildren();
    $("#delivery-list").replaceChildren();
    error.textContent = "";
  }
  async function api(path, method = "GET") {
    const epoch = session;
    const response = await fetch("/outbox/" + path, {
      method,
      headers: { Authorization: "Bearer " + key },
      cache: "no-store",
      redirect: "error",
    });
    const data = await response.json();
    if (epoch !== session) throw Error("Queue locked.");
    if (!response.ok) throw Error(data.detail || "Delivery request failed.");
    return data;
  }
  function report(e) {
    error.textContent = e.message || "Refresh to verify the last operation.";
  }
  async function refresh() {
    const state = await api("requests");
    error.textContent = "";
    login.hidden = true;
    board.hidden = false;
    paused = state.paused;
    $("#delivery-stop").textContent = paused ? "Resume" : "Pause & revoke";
    $("#delivery-state").innerHTML = [
      ["Tenant", state.tenant],
      ["Reviewer", state.operator],
      ["Reserved today", state.used + " / " + state.limit],
      ["Live delivery", paused ? "Paused" : "Enabled"],
    ]
      .map(([k, v]) => `<span>${k}<strong>${escapeText(v)}</strong></span>`)
      .join("");
    const list = $("#delivery-list");
    list.innerHTML = `<article class="panel"><h2>Approved ${escapeText(state.kind)} destination</h2><code>${escapeText(state.target)}</code></article>`;
    if (!state.requests.length)
      list.insertAdjacentHTML(
        "beforeend",
        "<p>No proposals yet. Use the agent key with POST /outbox/requests.</p>",
      );
    for (const r of state.requests) {
      const card = document.createElement("article");
      card.className = "panel";
      card.innerHTML = `<div class="bar"><strong>${escapeText(r.agent)}</strong><b>${pretty(r.status)}</b></div><small>${new Date(r.created * 1000).toLocaleString()} · ${escapeText(r.id)}</small>`;
      if (r.status === "pending") {
        const text = document.createElement("pre");
        text.textContent = r.message;
        card.append(text);
        card.insertAdjacentHTML(
          "beforeend",
          `<p>To ${escapeText(state.target)} · expires ${new Date(r.expires * 1000).toLocaleTimeString()}</p>`,
        );
      } else if (r.status === "blocked")
        card.insertAdjacentHTML("beforeend", `<p>${pretty(r.rule)}</p>`);
      const actions = document.createElement("div");
      actions.className = "actions";
      const choices =
        r.status === "pending"
          ? [
              ["approve", "Approve & send"],
              ["deny", "Deny"],
            ]
          : r.status === "unknown"
            ? [
                ["confirmed", "Confirm delivery"],
                ["not_delivered", "Mark undelivered"],
              ]
            : [];
      for (const [verb, label] of choices) {
        const button = document.createElement("button");
        button.className = "btn" + (verb === "approve" ? " primary" : "");
        button.textContent = label;
        button.disabled =
          verb === "approve" && (paused || state.used >= state.limit);
        button.onclick = async () => {
          if (
            !confirm(
              verb === "approve"
                ? "Send this exact message to " + state.target + " now?"
                : label + " for " + r.id + "?",
            )
          )
            return;
          actions.inert = true;
          try {
            await api("requests/" + r.id + "/" + verb, "POST");
            await refresh();
          } catch (e) {
            report(e);
            actions.inert = false;
          }
        };
        actions.append(button);
      }
      card.append(actions);
      list.append(card);
    }
  }
  login.onsubmit = async (e) => {
    e.preventDefault();
    key = $("#delivery-key").value.trim();
    $("#delivery-key").value = "";
    clearTimeout(timer);
    timer = setTimeout(lock, 300000);
    try {
      await refresh();
    } catch (e) {
      lock();
      report(e);
    }
  };
  $("#delivery-lock").onclick = lock;
  $("#delivery-refresh").onclick = () => refresh().catch(report);
  $("#delivery-audit").onclick = () =>
    api("audit")
      .then((data) => save(data, "delivery-audit"))
      .catch(report);
  $("#delivery-stop").onclick = async () => {
    if (
      !confirm(
        paused
          ? "Resume live delivery?"
          : "Revoke all pending deliveries? Reserved sends may still complete.",
      )
    )
      return;
    try {
      await api("control/" + (paused ? "resume" : "pause"), "POST");
      await refresh();
    } catch (e) {
      report(e);
    }
  };
  window.addEventListener("pagehide", lock);
  async function route(page) {
    lock();
    if (page !== "deliveries") return;
    login.hidden = true;
    try {
      const state = await get("/outbox/enabled");
      $("#delivery-setup").hidden = state.enabled;
      login.hidden = !state.enabled;
    } catch {
      error.textContent = "Delivery service unavailable.";
    }
  }
  return { route };
})();
