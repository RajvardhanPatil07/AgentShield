(() => {
  const policies = new Map([
    ["strict", "Strict"],
    ["review", "Review"],
    ["read_only", "Read only"],
  ]);
  const decisions = new Map([
    ["ALLOW", ["Allowed", "Would allow", "allow"]],
    ["BLOCK", ["Blocked", "Would block", "block"]],
    ["PENDING", ["Approval required", "Would ask for approval", "pending"]],
  ]);
  const cleanups = new WeakMap();
  const readable = (name) => String(name ?? "").replaceAll("_", " ");

  window.mountReplay = function mountReplay(root, record) {
    cleanups.get(root)?.();
    const card = document.createElement("div");
    card.className = "tm";
    root.replaceChildren(card);
    const events = record.events ?? [];
    if (!events.length) {
      card.textContent = "No recorded tool calls to replay.";
      return;
    }

    card.innerHTML = `
      <div class="tm-top">
        <div class="tm-title">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 5v6h6M3.4 10a9 9 0 1 1 1.7 8M12 7v5l3 2"/></svg>
          Time Machine
        </div>
        <label>Compare with<select class="field" aria-label="Alternative policy"></select></label>
      </div>
      <div class="tm-strip">
        <button type="button" data-play aria-label="Play replay">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4v16l13-8Z"/></svg>
        </button>
        <input type="range" min="1" step="1" aria-label="Recorded step">
        <span class="tm-count"></span>
      </div>
      <div class="tm-current" aria-live="polite" aria-atomic="true">
        <div class="tm-call"><strong></strong><code></code></div>
        <div class="tm-pair">
          <div class="tm-decision"><span></span><b></b><div></div></div>
          <div class="tm-decision"><span></span><b></b><div></div></div>
        </div>
      </div>
      <details><summary>Inspect proposal and rules</summary><dl></dl></details>
      <div class="tm-note">Replay compares recorded proposals without running tools or changing approvals.</div>`;
    const get = (selector) => card.querySelector(selector);
    const picker = get("select");
    const scrubber = get("input");
    const play = get("[data-play]");
    const panels = card.querySelectorAll(".tm-decision");
    const alternatives = [...policies.keys()].filter(
      (policy) =>
        policy !== record.policy && record.alternatives?.[policy]?.length,
    );
    const aligned = (event, policy) =>
      record.alternatives?.[policy]?.find(
        (item) =>
          item.step === event.step &&
          item.tool === event.tool &&
          item.target === event.target &&
          item.payload === event.payload,
      );
    for (const policy of alternatives) {
      picker.add(new Option(policies.get(policy), policy));
    }
    if (!alternatives.length) {
      picker.add(new Option("Unavailable", ""));
      picker.disabled = true;
    } else {
      const last = events.at(-1);
      picker.value =
        alternatives.find((policy) => {
          const other = aligned(last, policy);
          return other && other.verdict !== last.verdict;
        }) ?? alternatives[0];
    }
    scrubber.max = scrubber.value = events.length;
    scrubber.disabled = play.disabled = events.length === 1;

    function decision(panel, event, label, hypothetical) {
      const [title, comparison, tone] = decisions.get(event?.verdict) ?? [
        "Unavailable",
        "No matching step",
        "unknown",
      ];
      panel.querySelector("span").textContent = label;
      const badge = panel.querySelector("b");
      badge.textContent = hypothetical ? comparison : title;
      badge.dataset.tone = tone;
      panel.querySelector("div").textContent =
        event?.reason ?? "No decision recorded.";
    }

    function draw() {
      const number = Number(scrubber.value);
      const event = events[number - 1];
      const other = aligned(event, picker.value);
      const progress =
        events.length === 1 ? 1 : (number - 1) / (events.length - 1);
      scrubber.style.setProperty("--tm-progress", progress * 100 + "%");
      scrubber.setAttribute(
        "aria-valuetext",
        `Step ${number} of ${events.length}, ${readable(event.tool)}`,
      );
      get(".tm-count").textContent = `Step ${number} of ${events.length}`;
      get(".tm-call strong").textContent = readable(event.tool);
      get(".tm-call code").textContent = event.target;
      decision(
        panels[0],
        event,
        "Recorded · " + (policies.get(record.policy) ?? "Original"),
        false,
      );
      decision(
        panels[1],
        other,
        "Replay · " + (policies.get(picker.value) ?? "Unavailable"),
        true,
      );
      const fields = [
        ["Payload", event.payload || "No payload"],
        ["Sources", event.source_ids?.join(", ") || "None recorded"],
        ["Sensitivity", event.taint?.join(", ") || "No label"],
        ["Recorded rule", event.rule],
        ["Replay rule", other?.rule ?? "Unavailable"],
      ];
      get("dl").replaceChildren(
        ...fields.flatMap(([key, value]) => {
          const term = document.createElement("dt");
          const description = document.createElement("dd");
          term.textContent = key;
          description.textContent = value;
          return [term, description];
        }),
      );
    }

    let timer;
    function stop() {
      clearInterval(timer);
      timer = undefined;
      play.setAttribute("aria-label", "Play replay");
      get("[data-play] path").setAttribute("d", "M7 4v16l13-8Z");
    }
    function advance() {
      if (
        !card.isConnected ||
        root.firstElementChild !== card ||
        card.closest("[hidden]")
      ) {
        stop();
        return;
      }
      scrubber.value = Number(scrubber.value) + 1;
      draw();
      if (Number(scrubber.value) === events.length) stop();
    }
    play.onclick = () => {
      if (timer !== undefined) return stop();
      if (Number(scrubber.value) === events.length) {
        scrubber.value = 1;
        draw();
      }
      play.setAttribute("aria-label", "Pause replay");
      get("[data-play] path").setAttribute("d", "M6 4h4v16H6ZM14 4h4v16h-4Z");
      timer = setInterval(advance, 1800);
    };
    scrubber.oninput = picker.onchange = () => {
      stop();
      draw();
    };
    cleanups.set(root, stop);
    draw();
    return stop;
  };
})();
