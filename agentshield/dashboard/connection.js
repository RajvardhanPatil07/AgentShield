const connections = (() => {
  const el = (id) => document.getElementById(id);
  const stamp = (seconds) => new Date(seconds * 1000).toLocaleString();
  const modes = {local: "Local", cloud: "Cloud", hybrid: "Hybrid"};
  const error = el("connection-error");
  let state, selection, busy = false, version = 0, expiry;
  const hostedOrigin = "https://getagentshield.pages.dev";
  let authorization;
  const cloudWorkspace = url => url + (url === hostedOrigin ? "/account" : "/#connection");
  const cloudHome = url => url + (url === hostedOrigin ? "/account" : "/");
  el("authorize-device").onclick = () => {
    const name=el("pair-form").elements.name.value.trim();
    if (!name || !el("pair-form").elements.name.reportValidity()) return;
    const nonce=crypto.randomUUID();
    const params=new URLSearchParams({origin:location.origin,nonce,name});
    const popup=window.open(hostedOrigin+"/?"+params, "_blank", "popup,width=600,height=750");
    if (!popup) {
      error.textContent="Allow popups or use the manual pairing code below.";
      return;
    }
    authorization={popup,nonce,name,expires:Date.now()+300000};
  };
  window.addEventListener("message",event=>{
    if (!authorization || event.source!==authorization.popup || event.origin!==hostedOrigin ||
        event.data?.nonce!==authorization.nonce || !/^[a-f0-9]{32}$/.test(event.data.code) ||
        Date.now()>authorization.expires || selection!=="hybrid" || state.paired) return;
    const {name}=authorization;
    authorization=null;
    act("",{mode:"hybrid",name,code:event.data.code});
  });
  async function api(path = "", body) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);
    let result, data;
    try {
      result = await fetch("/connection" + path, body ? {
        method: "POST", headers: {"Content-Type":"application/json","X-AgentShield":"sandbox"},
        body: JSON.stringify(body), signal: controller.signal
      } : {cache: "no-store", signal: controller.signal});
      data = await result.json().catch(e => {
        if (controller.signal.aborted || result.ok) throw e;
        return {};
      });
    } catch (e) {
      if (controller.signal.aborted) throw new Error("Connection timed out. Refresh and check the current state before retrying.");
      throw new Error("Cannot reach the local server. Check your connection and retry.");
    } finally {
      clearTimeout(timeout);
    }
    if (result.status === 401) {
      location.assign("/auth/login");
      throw new Error("Sign in again.");
    }
    if (!result.ok) {
      throw new Error(typeof data.detail === "string" ? data.detail : "Check your connection and try again.");
    }
    if (!data || typeof data !== "object" || Array.isArray(data)) throw new Error("Invalid response from local server. Refresh before retrying.");
    return data;
  }

  function choose(mode) {
    selection = mode;
    const hybrid = mode === "hybrid";
    if (!hybrid) authorization=null;
    const hosted=state.url===hostedOrigin;
    el("authorize-device").hidden=!hosted || !hybrid || state.paired || state.problem === "invalid_pairing";
    if (hosted) {
      document.querySelector('[data-mode="cloud"] small').textContent="View remote decisions";
      el("pair-help").textContent="Choose a device name, then connect above. For manual pairing, select Pair device in the portal and enter the code below.";
    }
    document.querySelectorAll("[data-mode]").forEach(button => {
      button.setAttribute("aria-pressed", String(button.dataset.mode === mode));
    });
    const explanations = {
      local: "No new updates leave this device. Previously queued updates wait until you resume Hybrid.",
      cloud: hosted ? "Open the monitoring portal and pause local sync. Your inbox stays on this computer." : "Open the cloud inbox and pause device sync. Your local requests stay on this device.",
      hybrid: "Only new decision statuses, timestamps and random event IDs sync. Messages, targets and credentials stay here."
    };
    el("mode-info").textContent = mode !== "local" && !state.url ?
      "Set AGENTSHIELD_CLOUD_URL on the launcher and restart to connect a cloud workspace." : explanations[mode];
    el("cloud-link").hidden = !state.url || !hybrid;
    if (state.url) el("cloud-link").href = cloudWorkspace(state.url);
    el("pair-form").hidden = !hybrid || state.paired || !state.url || state.problem === "invalid_pairing";
    el("resume-sync").hidden = !hybrid || !state.paired || !state.matches || state.mode === "hybrid" || state.problem === "revoked";
    el("use-local").hidden = mode !== "local" || state.mode === "local";
    el("use-cloud").hidden = mode !== "cloud" || !state.url;
  }

  function renderDevice() {
    el("device-modes").hidden = false;
    el("forget-device").hidden = !state.paired && state.problem !== "invalid_pairing";
    const status = state.problem === "invalid_pairing" ? "Invalid pairing acknowledgement. Disconnect before pairing again." : state.problem === "revoked" ? "Access revoked. Disconnect before pairing again." :
      state.paired && !state.matches ? "Cloud address changed. Disconnect before pairing again." :
      state.mode === "hybrid" ? state.problem ? "Offline · retrying automatically" :
      state.synced ? "Last synced " + stamp(state.synced) : "Waiting for first sync" :
      state.mode === "cloud" ? "Cloud selected · local sync paused" : "Local only";
    const pressured = state.queue_limit && state.pending >= state.queue_limit * 0.8;
    el("mode-label").textContent = modes[state.mode] + " mode";
    el("sync-label").textContent = state.problem === "revoked" ? "Revoked" : state.problem === "invalid_pairing" ? "Pairing issue" : state.omitted ? "Sync gaps" :
      state.mode === "hybrid" ? (state.problem ? "Offline · " + state.pending + " queued" : state.pending + " queued") :
      state.pending ? state.pending + " paused" : "On this device";
    el("workspace-label").textContent = state.mode === "hybrid" ? "Hybrid · this device" : "Local workspace";
    const details = [state.paired && state.name, status];
    if (state.paired || state.pending) details.push(state.pending + " / " + state.queue_limit + " queued");
    if (state.synced && (state.problem || state.mode !== "hybrid")) details.push("Last successful sync " + stamp(state.synced));
    if (pressured) details.push("Sync queue nearly full. Reconnect to preserve remote history.");
    if (state.omitted) details.push(state.omitted + " decision update(s) omitted from cloud history because the sync queue reached its limit. Local records remain intact.");
    el("connection-state").textContent = details.filter(Boolean).join(" · ");
    choose(selection || state.mode);
  }

  function renderCloud() {
    const label = state.preview ? "Cloud preview" : "Cloud workspace";
    document.title = "AgentShield · " + label;
    el("workspace-label").textContent = el("mode-label").textContent = label;
    el("sync-label").textContent = state.devices.length + " paired";
    document.querySelector('.rail-links a[href="#deliveries"]').hidden = true;
    const help = document.querySelector("#console .desk-grid aside").children;
    help[1].querySelector("h2").textContent = "Cloud samples";
    help[1].querySelector("details").hidden = true;
    help[2].querySelector("h2").textContent = "Cloud storage";
    help[2].querySelector("p").textContent = "This inbox is stored on the server. Paired devices share decision metadata only.";
    help[2].querySelector("code").hidden = true;
    el("pairing").hidden = state.role !== "operator";
    el("connection-heading").textContent = "Paired devices";
    el("connection-state").textContent = state.devices.length ?
      "Showing the last ten decisions per device; retains up to " + state.retention_limit + " metadata events per device. Updates every ten seconds." : "No paired devices yet.";
    const devices = el("devices");
    if (devices.contains(document.activeElement)) return;
    devices.replaceChildren();
    for (const d of state.devices) {
      const card = document.createElement("section");
      const title = document.createElement("h3");
      title.textContent = d.name;
      const seen = document.createElement("p");
      seen.textContent = (Date.now()/1000 - d.seen < 35 ? "Online" : "Inactive") + " · Last seen " + stamp(d.seen);
      card.append(title,seen);
      if (d.retained !== undefined) {
        const retained = document.createElement("small");
        retained.textContent = d.retained + " retained decision updates";
        card.append(retained);
      }
      for (const event of d.events) {
        const row = document.createElement("p");
        const verdict = document.createElement("strong");
        verdict.textContent = event.status;
        row.append(verdict, stamp(event.occurred));
        card.append(row);
      }
      if (state.role === "operator") {
        const revoke = document.createElement("button");
        revoke.className = "btn deny";
        revoke.textContent = "Revoke device";
        revoke.onclick = () => {
          if (confirm("Revoke this device and erase its synced events?")) {
            revoke.blur();
            act("/revoke/" + d.id,{});
          }
        };
        card.append(revoke);
      }
      devices.append(card);
    }
  }

  async function refresh() {
    const ticket = ++version;
    try {
      const next = await api();
      if (version !== ticket) return;
      state = next;
      if (state.host === "cloud") renderCloud();
      else renderDevice();
    } catch (e) {
      if (ticket === version) el("connection-state").textContent = "Unavailable · " + e.message;
    }
  }
  async function act(path, body) {
    if (busy) return;
    busy = true;
    version++;
    error.textContent = "";
    el("connection").setAttribute("aria-busy","true");
    try {
      const data = await api(path,body);
      if (data.code) {
        clearTimeout(expiry);
        el("pair-code").textContent = data.code;
        el("new-code").textContent = "Replace code · expires in 5 minutes";
        expiry = setTimeout(() => el("pair-code").textContent = "Code expired",300000);
      }
      if (body.mode === "cloud") {
        location.assign(cloudHome(state.url));
        return;
      }
      el("pair-form").reset();
      selection = null;
      await refresh();
    } catch (e) { error.textContent = e.message; }
    finally {busy = false; el("connection").removeAttribute("aria-busy");}
  }
  document.querySelectorAll("[data-mode]").forEach(button => {
    button.onclick = () => choose(button.dataset.mode);
  });
  el("new-code").onclick = () => act("/code",{});
  el("pair-form").onsubmit = (event) => {
    event.preventDefault();
    act("",{mode:"hybrid", ...Object.fromEntries(new FormData(event.target))});
  };
  el("resume-sync").onclick = () => act("",{mode:"hybrid"});
  el("use-local").onclick = () => act("",{mode:"local"});
  el("use-cloud").onclick = () => act("",{mode:"cloud"});
  el("forget-device").onclick = () => {
    if (confirm("Erase this device’s pairing and queued updates? Revoke it separately in Cloud to erase synced history.")) act("",{mode:"forget"});
  };
  setInterval(() => { if (!busy && !document.hidden) refresh(); },10000);
  refresh();
  return {refresh};
})();
