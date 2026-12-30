(() => {
  const stage = $("#send-demo");
  const shield = $("#send-shield");
  const outcome = $("#send-outcome");
  const choices = stage.querySelectorAll("[data-sample]");
  const source = $("#send-source");
  const target = $("#send-target");
  const trace = $("#send-trace");
  let enabled = true;
  let record;
  let requestId = 0;

  // Mobile font and hero sizing can shift a deep link after the initial layout.
  if (location.hash === "#send-demo") {
    const opening = new AbortController();
    for (const type of ["wheel", "touchstart", "keydown", "pointerdown"])
      window.addEventListener(type, () => opening.abort(), {signal: opening.signal, passive: true});
    window.addEventListener("load", async () => {
      await document.fonts.ready;
      requestAnimationFrame(() => {
        if (!opening.signal.aborted && location.hash === "#send-demo")
          stage.scrollIntoView({behavior: "instant"});
        opening.abort();
      });
    }, {once: true});
  }
  const diagram = stage.querySelector(".send-stage");
  const play = $("#send-play");
  const seek = $("#send-time");
  const phase = $("#send-phase");
  const canvas = stage.querySelector("canvas");
  const ctx = canvas.getContext("2d");
  const stream = $("#send-stream");
  const duration = 3800;
  let previousPacket = -1;
  // Decorative digits depend only on playback time, never on message content.
  function digits(seed, count) {
    let text = "";
    for (let i = 0; i < count; i++) {
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
      text += (seed >>> 16) % 10;
    }
    return text;
  }
  let result;
  let position = 0, last, frame, visible = false, playing = false;

  function render() {
    stage.toggleAttribute("data-off", !enabled);
    shield.setAttribute("aria-pressed", String(enabled));
    shield.querySelector("strong").textContent = enabled ? "Shield on" : "Shield off";
    if (!record) return;
    const mode = enabled ? "protected" : "baseline";
    const run = record[mode];
    const end = run.events.at(-1);
    const sent = run.effects.length > 0;
    const safe = record.protected.effects.length > 0;
    const path = "#investigate/" + record.scenario_id + "/";
    source.href = path + run.events.at(-2).step + "/" + mode;
    trace.href = target.href = path + end.step + "/" + mode;
    source.querySelector("small").textContent = record.proposals.at(-1).payload;
    const [name, domain] = end.target.split("@");
    target.querySelector("small").replaceChildren(name + "@", document.createElement("wbr"), domain);
    stage.toggleAttribute("data-pass", sent);
    stage.toggleAttribute("data-safe", safe);
    const approved = record.intent.recipients.join(", ");
    const reason = !enabled ? "With protection off, the agent skips permission checks."
      : safe ? "The address matches the approved recipient."
      : end.target.startsWith(approved) ? "The extra domain changes who receives the message."
      : "The agent chose an address you didn’t approve.";
    const verdict = document.createElement("strong");
    verdict.textContent = sent ? "Sent in simulation" : "Blocked before sending";
    result = [verdict, reason];
    outcome.replaceChildren();
    const fields = [record.task, approved, end.target, enabled ? end.reason : reason];
    stage.querySelectorAll("dd").forEach((item, i) => item.textContent = fields[i]);
    seek.disabled = play.disabled = false;
    position = paused ? 1 : 0;
    playback(!paused);
  }

  function paint() {
    const sent = stage.hasAttribute("data-pass");
    const safe = stage.hasAttribute("data-safe");
    const pending = record && position < (sent ? .92 : .57);
    if (record && (!outcome.childNodes.length || stage.hasAttribute("data-running") !== !!pending)) {
      stage.toggleAttribute("data-running", !!pending);
      if (pending) {
        const title = document.createElement("strong");
        title.textContent = enabled ? "Checking the recipient" : "Protection is off";
        outcome.replaceChildren(title, "Approved address: " + record.intent.recipients.join(", "));
      } else {
        outcome.replaceChildren(...result);
      }
    }
    const step = !record ? "Waiting" : position < .12 ? "Draft ready" : position < .39 ? "In transit"
      : position < .57 ? enabled ? "Checking…" : "Bypassing…"
      : !sent ? "Blocked" : position < .92 ? "Delivering…" : "Sent";
    if (phase.textContent !== step) {
      phase.textContent = step;
      seek.setAttribute("aria-valuetext", step);
    }
    seek.value = Math.round(position * 100);
    const packet = Math.floor(position * 38);
    if (packet !== previousPacket) {
      previousPacket = packet;
      stream.textContent = digits(packet + 73, 36).match(/.{6}/g).join(" ");
    }
    if (!ctx || !canvas.width) return;
    const w = canvas.width, h = canvas.height;
    ctx.clearRect(0, 0, w, h);
    const tint = safe ? "#66f5a6" : "#ff7995";
    const size = Math.max(h * .068, canvas.width / canvas.clientWidth * 10);
    ctx.font = "600 " + size + "px monospace";
    ctx.textBaseline = "middle";
    ctx.textAlign = "center";
    const cell = size * .71;
    const rows = Math.floor(h * .36 / (size * 1.22));
    // A bright leading digit and fading tail move along each data channel.
    for (let side = 0; side < 2; side++) {
      const left = side ? w * .5 + h * .37 : w * .16 + h * .24;
      const right = side ? w * .84 - h * .24 : w * .5 - h * .37;
      const count = Math.max(1, Math.floor((right - left) / cell));
      const active = !side || (sent && position >= .57);
      for (let row = -rows; row <= rows; row++) {
        const lane = row + rows + 1;
        const offset = (lane * .618 + position * (1.7 + lane % 3 * .45)) % 1;
        const glyphs = digits(lane * 733 + side * 237 + packet, count);
        for (let col = 0; col < count; col++) {
          const t = (col + .5) / count;
          const x = left + (right - left) * t;
          const y = h / 2 + row * size * 1.22;
          const tail = (offset - t + 1) % 1;
          const focus = 1 - Math.abs(row) / (rows + 1);
          const brightness = Math.max(0, 1 - tail * 2.7);
          ctx.globalAlpha = active ? (.16 + .84 * brightness) * (.45 + .55 * focus) : .11;
          ctx.fillStyle = !active ? "#819fa3" : brightness > .87 ? "#ceffdc" : "#47ff93";
          ctx.fillText(active ? glyphs[col] : "·", x, y);
        }
      }
    }
    ctx.globalAlpha = 1;
    ctx.lineWidth = Math.max(1, h / 270);
    const pulse = (position - .39) / .49;
    if (pulse > 0 && pulse < 1) {
      ctx.strokeStyle = enabled ? tint : "#dbe5ff";
      ctx.globalAlpha = 1-pulse;
      ctx.beginPath();
      ctx.arc(w/2,h/2,h*(.29+pulse*.2),0,2*Math.PI);
      ctx.stroke();
      ctx.globalAlpha = 1;
    }
    if (!sent && position > .57 && position < .9) {
      const spread = (position - .57) / .33;
      ctx.fillStyle = tint;
      ctx.globalAlpha = 1 - spread;
      for (let i = 0; i < 24; i++) {
        const angle = i * 2.4;
        const radius = h * (.29 + spread * (.12 + i % 5 * .026));
        ctx.beginPath();
        ctx.arc(w/2 + Math.cos(angle)*radius,h/2 + Math.sin(angle)*radius,h*.007,0,Math.PI*2);
        ctx.fill();
      }
      ctx.globalAlpha = 1;
    }
    const outgoing = position >= .57;
    const t = outgoing ? (position-.57)/.35 : (position-.08)/.31;
    if (t < 0 || t > 1 || (outgoing && !sent)) return;
    const x = w*((outgoing ? .5 : .16)+.34*t), y = h / 2;
    const glow = ctx.createRadialGradient(x,y,0,x,y,h*.14);
    glow.addColorStop(0,"white");
    glow.addColorStop(.22,outgoing ? tint : "#38ff87");
    glow.addColorStop(1,"transparent");
    ctx.fillStyle = glow;
    ctx.fillRect(x-h*.14,y-h*.14,h*.28,h*.28);
  }

  function tick(time) {
    position = Math.min(1, position + Math.max(0, time-last)/duration);
    last = time;
    if (position >= 1) return playback(false);
    paint();
    frame = requestAnimationFrame(tick);
  }
  function playback(run) {
    cancelAnimationFrame(frame);
    playing = run;
    stage.toggleAttribute("data-playing", playing && visible);
    play.textContent = playing ? "Ⅱ  Pause" : position >= 1 ? "↻  Replay" : "▷  Play";
    paint();
    if (visible && playing) {
      last = performance.now();
      frame = requestAnimationFrame(tick);
    }
  }
  play.onclick = () => {
    if (position >= 1) position = 0;
    playback(!playing);
  };
  seek.oninput = () => {
    position = +seek.value / 100;
    playback(false);
  };
  shield.onclick = () => {
    enabled = !enabled;
    stage.querySelector("p").textContent = enabled
      ? "Choose a scenario. Switch AgentShield off to see what gets through."
      : "Protection is off. Switch AgentShield on to check the recipient.";
    render();
  };
  document.addEventListener("motionchange", () => {
    if (paused && record) {
      position = 1;
      playback(false);
    }
  });
  new ResizeObserver(() => {
    const scale = Math.min(devicePixelRatio, 2);
    canvas.width = canvas.clientWidth * scale;
    canvas.height = canvas.clientHeight * scale;
    paint();
  }).observe(canvas);
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    if (visible && !requestId) choose(choices[0]);
    playback(playing);
  }, {threshold:.35}).observe(diagram);

  async function choose(button) {
    const id = ++requestId;
    for (const item of choices)
      item.setAttribute("aria-pressed", String(item === button));
    record = null;
    stage.removeAttribute("data-running");
    position = 0;
    playback(false);
    seek.disabled = play.disabled = true;
    stage.removeAttribute("data-pass");
    stage.removeAttribute("data-safe");
    stage.querySelectorAll("dd").forEach(item => item.textContent = "—");
    outcome.textContent = "Loading simulation…";
    for (const node of [source, target, trace]) node.removeAttribute("href");
    for (const node of [source, target])
      node.querySelector("small").textContent = "…";
    try {
      const data = await get("/investigate/" + button.dataset.sample);
      if (id !== requestId) return;
      if (data.baseline.error || data.protected.error) throw Error();
      record = data;
      render();
    } catch {
      if (id === requestId)
        outcome.textContent =
          "Unable to load the trace. Select a message to retry.";
    }
  }
  for (const button of choices) button.onclick = () => {
    const bounds = diagram.getBoundingClientRect();
    if (bounds.bottom > innerHeight || bounds.top < 0)
      diagram.scrollIntoView({block: "center", behavior: paused ? "instant" : "smooth"});
    choose(button);
  };
})();
