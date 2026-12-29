const el = (id) => document.getElementById(id);
function node(tag, text, cls = "") {
  const item = document.createElement(tag);
  item.textContent = text;
  item.className = cls;
  return item;
}
const stamp = (seconds) => new Date(seconds * 1000).toLocaleString();
const online = (d) => Date.now() / 1000 - d.seen < 40;
const blocked = (e) => ["blocked", "denied"].includes(e.status);
export function workspace(client, run, onNavigate) {
  let devices = [],
    events = [],
    view = "overview",
    limit = 30,
    sample = false,
    revision = 0,
    account,
    selected;
  const tabs = [...document.querySelectorAll("[data-view]")];
  const list = el("devices"),
    dialog = el("confirm"),
    rename = el("rename");
  for (const status of [
    "allowed",
    "blocked",
    "denied",
    "approved",
    "pending",
    "expired",
    "revision",
    "revoked",
  ])
    el("decision").add(new Option(status, status));
  function navigate(name, focus = true) {
    view = name;
    for (const tab of tabs) {
      if (tab.dataset.view === view) {
        tab.setAttribute("aria-current", "page");
        el("view-title").textContent = tab.textContent;
        document.title = tab.textContent + " · AgentShield";
      } else tab.removeAttribute("aria-current");
    }
    for (const screen of document.querySelectorAll("[data-screen]"))
      screen.hidden = screen.id !== view;
    list.hidden = !["overview", "fleet"].includes(view);
    if (focus) el("view-title").focus();
    if (view === "activity") history();
    if (focus) onNavigate();
  }
  for (const tab of tabs) tab.onclick = () => navigate(tab.dataset.view);
  function rows(root, items, empty) {
    root.replaceChildren();
    if (!items.length) root.append(node("p", empty));
    for (const e of items) {
      const row = node("section", "", "row entry-row");
      const date = node("time", stamp(e.occurred));
      date.dateTime = new Date(e.occurred * 1000).toISOString();
      row.append(node("b", e.status, e.status), node("span", e.name), date);
      root.append(row);
    }
  }
  function history() {
    const term = el("filter").value.trim().toLowerCase(),
      status = el("decision").value;
    const results = events.filter(
      (e) =>
        (!status || e.status === status) &&
        [e.status, e.name, stamp(e.occurred)].some((s) =>
          s.toLowerCase().includes(term),
        ),
    );
    el("matches").textContent =
      results.length + " matching decisions · newest first";
    rows(
      el("history"),
      results.slice(0, limit),
      events.length
        ? "No matches. Clear the search or change the decision filter."
        : "No decisions yet. Run a sample request on a connected device.",
    );
    el("more").hidden = results.length <= limit;
  }
  el("filter").oninput = el("decision").onchange = () => {
    limit = 30;
    history();
  };
  el("more").onclick = () => {
    limit += 30;
    history();
  };
  function progress() {
    const count = events.length
      ? 3
      : devices.length
        ? 2
        : el("installed").getAttribute("aria-pressed") === "true"
          ? 1
          : 0;
    el("progress").value = count;
    el("progress-label").textContent = count + " of 3";
    el("setup").hidden = sample ? false : count === 3;
    el("installed").disabled = !!devices.length;
  }
  el("installed").onclick = () => {
    const button = el("installed");
    button.setAttribute(
      "aria-pressed",
      String(button.getAttribute("aria-pressed") !== "true"),
    );
    progress();
  };
  el("profile-edit").onsubmit = (e) => {
    e.preventDefault();
    const name = el("nickname").value.trim();
    if (!name) return;
    run(e.target.querySelector("button"), async () => {
      const { error } = await client.auth.updateUser({
        data: { display_name: name },
      });
      if (error) throw Error("Unable to save the name. Try again.");
      el("status").textContent = "Profile saved.";
    });
  };
  function render() {
    events = devices
      .flatMap((d) => d.events.map((e) => ({ ...e, name: d.name })))
      .sort((a, b) => b.occurred - a.occurred);
    const inactive = devices.filter((d) => !online(d)),
      problems = events.filter(blocked);
    const counts = el("counts");
    counts.replaceChildren();
    for (const [label, value, destination] of [
      ["Online devices", devices.length - inactive.length, "fleet"],
      ["Decisions", events.length, "activity"],
      ["Blocked or denied", problems.length, "alerts"],
    ]) {
      const button = node("button", label);
      button.prepend(node("strong", String(value)));
      button.onclick = () => navigate(destination);
      counts.append(button);
    }
    counts.hidden = el("recent").hidden = !devices.length;
    progress();
    el("inbox-test").hidden = sample;
    el("sample").setAttribute("aria-pressed", String(sample));
    el("sample").textContent = sample
      ? "Exit sample workspace"
      : "Try sample workspace";
    el("issue").disabled = sample;
    el("export-data").disabled = sample || !account;
    rows(
      el("recent"),
      events.slice(0, 5),
      "Waiting for your first decision. Run a sample in Inbox with Hybrid enabled.",
    );
    el("recent").prepend(node("h2", "Recent decisions"));
    rows(
      el("warnings"),
      problems.slice(0, 50),
      inactive.length ? "" : "No recent blocks or inactive devices.",
    );
    for (const d of inactive)
      el("warnings").prepend(
        node(
          "p",
          d.name +
            " stopped reporting. Last contact " +
            stamp(d.seen) +
            ". Open the local app and check Hybrid.",
        ),
      );
    if (problems.length > 50)
      el("warnings").append(
        node(
          "p",
          "Showing 50 latest blocks and denials. Use Activity for older decisions.",
        ),
      );
    history();
    const focused = list.contains(document.activeElement)
      ? document.activeElement.dataset.action
      : null;
    list.replaceChildren();
    if (!devices.length)
      list.append(
        node(
          "p",
          "No devices paired. Start the local dashboard and choose Pair device.",
        ),
      );
    for (const d of devices) {
      const panel = node("article", ""),
        head = node("section", "", "line");
      head.append(
        node("h2", d.name),
        node(
          "span",
          online(d) ? "Online" : "Inactive",
          online(d) ? "online" : "",
        ),
      );
      panel.append(
        head,
        node(
          "p",
          "Last contact " +
            stamp(d.seen) +
            " · " +
            d.events.length +
            " retained decisions",
        ),
      );
      const track = node("section", "", "track");
      track.setAttribute("aria-hidden", "true");
      for (const e of d.events.slice(0, 30).reverse()) {
        const bar = node("i", "", e.status);
        bar.title = e.status + " · " + stamp(e.occurred);
        track.append(bar);
      }
      if (d.events.length) panel.append(track);
      if (!sample) {
        for (const [text, modal] of [
          ["Rename", rename],
          ["Revoke device", dialog],
        ]) {
          const button = node(
            "button",
            text,
            modal === dialog ? "link danger" : "link",
          );
          button.dataset.action = d.id + modal.id;
          button.onclick = () => {
            selected = d.id;
            modal.returnValue = "";
            if (modal === rename) modal.querySelector("input").value = d.name;
            else
              modal.querySelector("h2").textContent = "Revoke " + d.name + "?";
            modal.showModal();
          };
          panel.append(button);
        }
      }
      list.append(panel);
    }
    if (focused)
      Array.from(list.querySelectorAll("button"))
        .find((b) => b.dataset.action === focused)
        ?.focus({ preventScroll: true });
  }
  async function refresh() {
    if (!account || sample || document.hidden) return;
    const ticket = ++revision;
    try {
      const { data, error } = await client.rpc("shield_history");
      if (ticket !== revision) return;
      if (error || !Array.isArray(data)) throw Error();
      if (devices.length < data.length)
        document.dispatchEvent(new Event("portal-paired"));
      devices = data;
      el("sync").textContent =
        "Updated " +
        new Date().toLocaleTimeString() +
        " · Refreshes every 15 seconds";
      render();
    } catch {
      if (ticket === revision) {
        document.dispatchEvent(new Event("portal-sync-error"));
        el("sync").textContent =
          "Sync unavailable. Displayed information may be stale. Retrying in 15 seconds.";
        el("export-data").disabled = true;
      }
    }
  }
  el("sample").onclick = () => {
    revision++;
    sample = !sample;
    const now = Math.floor(Date.now() / 1000);
    devices = sample
      ? [
          {
            name: "Demo laptop",
            seen: now,
            events: ["blocked", "allowed", "pending"].map((status, i) => ({
              status,
              occurred: now - 60 * i,
            })),
          },
        ]
      : [];
    el("sync").textContent = sample
      ? "Sample workspace · fictional decisions"
      : "Loading devices…";
    render();
    if (!sample) refresh();
  };
  el("refresh").onclick = () => (sample ? el("sample").click() : refresh());
  dialog.onclose = () => {
    if (dialog.returnValue !== "revoke" || !account) return;
    const id = selected;
    run(el("issue"), async () => {
      const { error } = await client.rpc("shield_revoke", { device_id: id });
      if (error) throw Error("Revocation failed. Refresh and retry.");
      await refresh();
    });
  };
  rename.querySelector("button").onclick = () => rename.close();
  rename.querySelector("form").onsubmit = (e) => {
    e.preventDefault();
    const label = rename.querySelector("input").value.trim();
    if (!label) return;
    const id = selected;
    rename.close();
    run(el("issue"), async () => {
      const { data, error } = await client.rpc("shield_rename", {
        device_id: id,
        label,
      });
      if (error || !data)
        throw Error("Could not rename this device. Refresh and retry.");
      await refresh();
    });
  };
  el("export-data").onclick = () => {
    if (!account || sample) return;
    const file = new Blob(
      [JSON.stringify({ email: account.email, devices }, null, 2)],
      { type: "application/json" },
    );
    const link = document.createElement("a");
    link.href = URL.createObjectURL(file);
    link.download = "agentshield-history.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  };
  document.addEventListener("visibilitychange", refresh);
  window.addEventListener("online", refresh);
  window.addEventListener("offline", () => {
    if (account)
      el("sync").textContent = "Offline · showing the last successful sync.";
  });
  setInterval(refresh, 15000);
  return (user) => {
    account = user;
    revision++;
    devices = [];
    events = [];
    sample = false;
    selected = null;
    limit = 30;
    el("profile").textContent = user?.email || "";
    el("nickname").value = user?.user_metadata?.display_name || "";
    el("installed").setAttribute("aria-pressed", "false");
    for (const modal of [dialog, rename]) {
      modal.returnValue = "";
      modal.close();
      modal.querySelector("form").reset();
    }
    el("delete-account").reset();
    el("filter").value = el("decision").value = "";
    for (const id of [
      "devices",
      "history",
      "recent",
      "warnings",
      "counts",
      "matches",
    ])
      el(id).replaceChildren();
    el("setup").hidden = true;
    el("issue").disabled = false;
    el("export-data").disabled = true;
    el("sync").textContent = "Loading devices…";
    if (user) {
      navigate("overview", false);
      setTimeout(refresh, 0);
    }
  };
}
