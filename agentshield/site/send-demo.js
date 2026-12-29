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

  function render() {
    stage.toggleAttribute("data-off", !enabled);
    shield.setAttribute("aria-pressed", String(enabled));
    shield.querySelector("strong").textContent = enabled
      ? "Shield on"
      : "Shield off";
    if (!record) return;
    const mode = enabled ? "protected" : "baseline";
    const run = record[mode];
    const end = run.events.at(-1);
    const sent = run.effects.length > 0;
    const path = "#investigate/" + record.scenario_id + "/";
    const read = run.events.at(-2);
    source.href = path + read.step + "/" + mode;
    trace.href = target.href = path + end.step + "/" + mode;
    source.querySelector("small").textContent = record.proposals.at(-1).payload;
    source.querySelector("i").className =
      "atlas " + (read.tool === "read_file" ? "art-file" : "art-mail");
    const [name, domain] = end.target.split("@");
    target
      .querySelector("small")
      .replaceChildren(name + "@", document.createElement("wbr"), domain);
    stage.toggleAttribute("data-pass", sent);
    const verdict = document.createElement("strong");
    verdict.textContent = sent
      ? "Sent in simulation"
      : "Blocked before sending";
    outcome.replaceChildren(
      verdict,
      enabled
        ? end.reason
        : "With protection off, the agent skips permission checks.",
    );
  }

  async function choose(button) {
    const id = ++requestId;
    for (const item of choices)
      item.setAttribute("aria-pressed", String(item === button));
    record = null;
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
  for (const button of choices) button.onclick = () => choose(button);
  shield.onclick = () => {
    enabled = !enabled;
    kick = 1;
    render();
    draw(performance.now());
  };

  const canvas = shield.querySelector("canvas");
  const ctx = canvas.getContext("2d");
  if (!ctx) canvas.className = "atlas art-shield";
  let yaw = -0.28,
    pitch = 0,
    aim = -0.28,
    tilt = 0,
    kick = 0;
  let frame,
    visible = false;
  const outline = [
    [0, -78],
    [17, -67],
    [38, -59],
    [66, -53],
    [65, -12],
    [62, 9],
    [54, 29],
    [41, 48],
    [22, 65],
    [0, 79],
  ];
  outline.push(
    ...outline
      .slice(1, -1)
      .reverse()
      .map(([x, y]) => [-x, y]),
  );

  function draw(time) {
    if (!ctx) return;
    const t = paused ? 0 : time / 1000;
    const y = paused ? -0.28 : yaw + 0.16 * Math.sin(t * 1.4) + kick * 0.69;
    const x = paused ? 0 : pitch + 0.09 * Math.cos(t);
    const hue = enabled ? 166 : 216;
    const metal = (light) => `hsl(${hue} ${enabled ? 85 : 16}% ${light}%)`;
    ctx.setTransform(2, 0, 0, 2, 240, 240);
    ctx.clearRect(-120, -120, 240, 240);
    ctx.translate(0, Math.sin(t * 1.8) * 4);
    const project = ([a, b], z) => {
      const depth = z * Math.cos(y) - a * Math.sin(y);
      const scale = 470 / (470 - depth * Math.cos(x) - b * Math.sin(x));
      return [
        (a * Math.cos(y) + z * Math.sin(y)) * scale,
        (b * Math.cos(x) - depth * Math.sin(x)) * scale,
      ];
    };
    function polygon(points, fill) {
      ctx.beginPath();
      for (const p of points) ctx.lineTo(...p);
      ctx.closePath();
      ctx.fillStyle = fill;
      ctx.fill();
    }
    function ring(radius, z) {
      return outline.map(([a, b]) => project([a * radius, b * radius], z));
    }
    const halo = ctx.createRadialGradient(0, 0, 30, 0, 0, 118);
    halo.addColorStop(0, metal(30));
    halo.addColorStop(1, "transparent");
    ctx.fillStyle = halo;
    ctx.fillRect(-120, -120, 240, 240);
    for (let i = 0; i < 3; i++) {
      ctx.beginPath();
      const angle = (i * Math.PI) / 3 + t * 0.13;
      ctx.ellipse(0, 0, 109, 85, angle, 0, Math.PI * 2);
      ctx.strokeStyle = "rgba(173,224,255,.19)";
      ctx.lineWidth = 0.7;
      ctx.stroke();
      const a = t * 0.82 + i * 2;
      ctx.beginPath();
      ctx.arc(
        109 * Math.cos(a) * Math.cos(angle) -
          85 * Math.sin(a) * Math.sin(angle),
        109 * Math.cos(a) * Math.sin(angle) +
          85 * Math.sin(a) * Math.cos(angle),
        2,
        0,
        Math.PI * 2,
      );
      ctx.fillStyle = metal(85);
      ctx.fill();
    }
    // Project successive cross sections of the beveled rim, back to front.
    let previous = ring(0.94, -16);
    polygon(previous, metal(22));
    for (const [radius, z, light] of [
      [1, -11, 36],
      [1, 9, 25],
      [0.96, 15, 68],
      [0.89, 15, 47],
      [0.84, 11, 28],
    ]) {
      const next = ring(radius, z);
      next.forEach((point, i) => {
        const j = (i + 1) % next.length;
        const sheen = Math.cos((i * 2 * Math.PI) / next.length + y + 0.6);
        polygon(
          [previous[i], previous[j], next[j], point],
          metal(light + sheen * 18),
        );
      });
      previous = next;
    }
    const face = ctx.createRadialGradient(-30 + y * 30, -55, 0, 0, 0, 105);
    face.addColorStop(0, metal(84));
    face.addColorStop(0.52, metal(38));
    face.addColorStop(1, metal(12));
    polygon(previous, face);
    ctx.lineJoin = ctx.lineCap = "round";
    ctx.lineWidth = 11;
    for (let z = 14; z <= 21; z++) {
      ctx.strokeStyle = z === 21 ? "white" : metal(24);
      ctx.beginPath();
      for (const p of enabled
        ? [
            [-28, 0],
            [-7, 21],
            [31, -23],
          ]
        : [
            [-24, -24],
            [24, 24],
          ])
        ctx.lineTo(...project(p, z));
      ctx.stroke();
    }
  }

  function animate(time) {
    yaw += (aim - yaw) * 0.1;
    pitch += (tilt - pitch) * 0.1;
    kick *= 0.92;
    draw(time);
    if (visible && !paused) frame = requestAnimationFrame(animate);
  }
  function refresh() {
    cancelAnimationFrame(frame);
    if (visible) animate(performance.now());
  }
  shield.onpointermove = (event) => {
    const box = canvas.getBoundingClientRect();
    aim = ((event.clientX - box.left) / box.width - 0.5) * 1.4;
    tilt = (0.5 - (event.clientY - box.top) / box.height) * 0.8;
  };
  shield.onpointerleave = () => {
    aim = -0.28;
    tilt = 0;
  };
  document.addEventListener("motionchange", refresh);
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    if (visible && !requestId) choose(choices[0]);
    refresh();
  }).observe(stage);
})();
