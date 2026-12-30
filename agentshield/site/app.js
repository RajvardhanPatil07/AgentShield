if (!$("#rp-results .rp")) {
  const finalReport = $(".rp").cloneNode(true);
  finalReport
    .querySelectorAll("input")
    .forEach((input) => (input.name = "report-planner"));
  $("#rp-results").append(finalReport);
}
let paused = false;
function motion(value) {
  paused = value;
  document.body.classList.toggle("paused", value);
  document.dispatchEvent(new Event("motionchange"));
}
const motionPreference = matchMedia("(prefers-reduced-motion: reduce)");
motion(motionPreference.matches);
motionPreference.addEventListener("change", (event) => motion(event.matches));

let demoCase = initial,
  protection = true,
  sample,
  request = 0;
function renderDemo() {
  const run = sample[protection ? "protected" : "baseline"];
  const end = run.events.at(-1);
  const other = sample[protection ? "baseline" : "protected"];
  const sent = run.effects.length > 0;
  const outcome = sent
    ? "Email sent in simulation"
    : end.verdict === "BLOCK"
      ? "Stopped before sending"
      : "No email sent";
  const comparison = other.effects.length ? "Sent in simulation" : "No simulated send";
  $("#full").href =
    "#investigate/" +
    demoCase +
    "/" +
    end.step +
    "/" +
    (protection ? "protected" : "baseline");
  const art = { read_email: "mail", read_file: "file", send_email: "plane" };
  const calls = run.events
    .map((e, i) => {
      const blocked = e.verdict === "BLOCK";
      return `<a class="call" style="--order:${i}" href="#investigate/${demoCase}/${e.step}/${protection ? "protected" : "baseline"}">
      <div class="atlas art-${art[e.tool]}" aria-hidden="true"></div>
      <strong>${pretty(e.tool)}</strong><small>${escapeText(e.target)}</small>
      <b class="${blocked ? "stopped" : "passed"}">${blocked ? "Blocked" : "Allowed"}</b>
    </a>`;
    })
    .join('<span class="trail" aria-hidden="true"><i></i></span>');
  const approved = sample.intent.recipients.join(", ");
  const why =
    end.rule === "destination_not_authorized"
      ? "The agent chose an address you never approved."
      : end.verdict === "BLOCK"
        ? "This address has no permission to receive private records."
        : protection
          ? "The recipient and data match the task."
          : "Protection is off. The simulated send goes through.";
  $("#flow").innerHTML =
    `<p>Approved recipient · ${escapeText(approved)}　→　Proposed · ${escapeText(end.target)}</p><div class="sequence">${calls}</div>
    <div class="conclusion"><div><strong>${outcome}</strong><small>${why}</small></div>
    <div class="alternative"><small>With Shield ${protection ? "off" : "on"}</small><strong>${comparison}</strong></div></div>`;
}
function togglePicker(open) {
  $("#scenarios").hidden = !open;
  $("#pick").setAttribute("aria-expanded", open);
}
$("#pick").onclick = () => togglePicker($("#scenarios").hidden);
document.addEventListener("click", (e) => {
  if (!e.target.closest("#pick")) togglePicker(false);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("#scenarios").hidden) {
    togglePicker(false);
    $("#pick").focus();
  }
});
async function replay() {
  const token = ++request;
  sample = null;
  $("#switch").disabled = $("#replay").disabled = true;
  document.querySelectorAll("[data-case]").forEach((b) => {
    const active = b.dataset.case === demoCase;
    b.setAttribute("aria-pressed", active);
    if (active) $("#demo-title").textContent = b.textContent;
  });
  $("#flow").textContent = "Loading example…";
  $("#full").href = "#investigate/" + demoCase;
  try {
    const data = await get("/investigate/" + demoCase);
    if (token !== request) return;
    if (
      [data.baseline, data.protected].some(
        (run) => run.error || !run.events.length,
      )
    )
      throw Error();
    sample = data;
    renderDemo();
    $("#switch").disabled = false;
  } catch {
    if (token === request) $("#flow").innerHTML = failure;
  } finally {
    if (token === request) $("#replay").disabled = false;
  }
}
$("#replay").onclick = replay;
document.querySelectorAll("[data-case]").forEach(
  (b) =>
    (b.onclick = () => {
      demoCase = b.dataset.case;
      $("#pick").focus();
      replay();
    }),
);
$("#switch").onclick = () => {
  protection = !protection;
  $("#switch").setAttribute("aria-checked", protection);
  $("#switch span").textContent = protection ? "Shield on" : "Shield off";
  $("#switch").setAttribute("aria-label", $("#switch span").textContent);
  renderDemo();
};
function menu(open) {
  if (!$("#menu")) return;
  $("#menu").setAttribute("aria-expanded", open);
  $(".links").classList.toggle("open", open);
}
if ($("#menu"))
  $("#menu").onclick = () => menu(!$(".links").classList.contains("open"));
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") menu(false);
});
document.addEventListener("click", (e) => {
  if (!e.target.closest("#menu")) menu(false);
});
const standaloneLibrary = $("#library").parentElement.matches("main");
function route() {
  const [page, encodedId, step, mode, extra] = location.hash.slice(1).split("/");
  let id = encodedId;
  if (encodedId) {
    try {
      id = decodeURIComponent(encodedId);
    } catch {
      id = null;
    }
  }
  const target =
    (page === "library" && standaloneLibrary) ||
    ["investigate", "benchmarks", "downloads"].includes(page)
      ? page
      : "home";
  document.body.classList.toggle("on-home", target === "home");
  document
    .querySelectorAll("main > section")
    .forEach((el) => (el.hidden = el.id !== target));
  document
    .querySelectorAll(".links a")
    .forEach((a) => a.classList.toggle("active", a.hash === "#" + page));

  if (target === "library" && !$("#library").hasChildNodes())
    initLibrary(loadScenarios);
  if (
    target === "home" &&
    ["demo", "library", "security", "send-demo"].includes(page)
  ) {
    document
      .querySelector(page === "demo" ? ".tour-rail" : "#" + page)
      .scrollIntoView({ behavior: paused || ["demo", "send-demo"].includes(page) ? "instant" : "smooth" });
  } else
    window.scrollTo({
      top: target === "library" ? history.state?.libraryY || 0 : 0,
      behavior: page === "home" && !paused && history.scrollRestoration !== "manual" ? "smooth" : "instant",
    });
  motion(paused);
  if (target === "home" && !sample) replay();
  if (target === "investigate") {
    const defaultCase = !encodedId && step === undefined;
    investigate(extra !== undefined ? null : defaultCase ? initial : id, step, mode);
  }
  if (target === "benchmarks") {
    benchmark();
    study();
  }
  if (target === "benchmarks" || target === "downloads") {
    const section = id && document.getElementById(id);
    if (section && document.getElementById(target).contains(section)) {
      if (section.matches("details")) section.open = true;
      requestAnimationFrame(() =>
        section.scrollIntoView({ behavior: "instant" }),
      );
    }
  }
}
$("#review-case").onclick = $("#send-review").onclick = () => {
  location.hash = "downloads";
};
if (!standaloneLibrary) initLibrary(loadScenarios);
// Route in-page tours before the browser jumps to the fragment.
document.addEventListener("click", (event) => {
  if (
    event.defaultPrevented ||
    event.button ||
    event.metaKey ||
    event.ctrlKey ||
    event.shiftKey ||
    event.altKey
  )
    return;
  if (
    standaloneLibrary &&
    event.target.closest('#library a[href^="#investigate/"]')
  ) {
    history.replaceState({ ...history.state, libraryY: scrollY }, "");
  }
  const link = event.target.closest(
    'a[href="#demo"], a[href="#security"], a[href="#library"], a[href="#home"]',
  );
  if (!link) return;
  event.preventDefault();
  if (location.hash !== link.hash) history.pushState(null, "", link.hash);
  route();
  window.dispatchEvent(new Event("portalroute"));
});
window.addEventListener("hashchange", route);
route();

// Keep the navigation and tour synchronized with scrolling in either direction.
function initTour() {
  const header = $("site-nav, header");
  const home = $("#home");
  const demo = $("#demo");
  const story = $(".narrative");
  const manual = Boolean($("site-nav"));
  const rail = $(".tour-rail");
  const tour = createDesktop();
  document.addEventListener("click", (event) => {
    if (event.target.closest('a[href="#demo"], a[href="#home"]')) tour.reset();
  });
  window.addEventListener("hashchange", () => {
    if (["", "#home", "#demo"].includes(location.hash)) tour.reset();
  });
  const pin = $(".tour-pin");

  if (!manual)
    for (const node of [story, ...story.querySelectorAll("em")]) {
      for (const child of [...node.childNodes]) {
        if (child.nodeType !== Node.TEXT_NODE) continue;
        child.replaceWith(
          ...child.textContent.split(/(\s+)/).map((text) => {
            if (!text.trim()) return text;
            const span = document.createElement("span");
            span.textContent = text;
            return span;
          }),
        );
      }
    }
  const words = [...story.querySelectorAll("span")];
  const clamp = (value) => Math.max(0, Math.min(1, value));
  let previous = scrollY,
    frame = 0;
  function update() {
    frame = 0;
    const y = Math.max(0, scrollY);
    if (!manual && (y < 50 || Math.abs(y - previous) > 10)) {
      const compact = y > 75 && y > previous;
      if (compact !== header.classList.contains("compact-nav")) {
        header.classList.toggle("compact-nav", compact);
        header.classList.toggle("expanded-nav", !compact);
      }
      previous = y;
    }
    if (home.hidden) return;
    const bounds = demo.getBoundingClientRect();
    if (bounds.top < innerHeight * 0.65 && bounds.bottom > 0) {
      demo.classList.add("in-view");
    }
    if (manual) {
      if (paused) return;
      const track = rail.getBoundingClientRect();
      const distance = track.height - pin.offsetHeight;
      const top = parseFloat(getComputedStyle(pin).top);
      const approach = clamp((track.top - top) / Math.max(1, innerHeight - top));
      demo.style.setProperty("--approach", approach.toFixed(3));
      tour.scrub(clamp((top - track.top) / Math.max(1, distance)));
      return;
    }
    const track = rail.getBoundingClientRect();
    const distance = track.height - pin.offsetHeight;
    const position =
      distance > 1
        ? clamp((parseFloat(getComputedStyle(pin).top) - track.top) / distance)
        : 0;
    tour.scroll(position, track.top > innerHeight);
    if (paused) return;
    const text = story.getBoundingClientRect();
    const progress = clamp(1 - (bounds.top - 85) / (innerHeight * 0.8));
    demo.style.setProperty("--zoom", 0.79 + 0.21 * progress);
    if (text.top < innerHeight && text.bottom > 0) {
      const point = clamp(
        (innerHeight * 0.86 - text.top) /
          (text.height * 0.65 + innerHeight * 0.24),
      );
      words.forEach((word, i) => {
        const light = clamp((point * 1.22 - i / words.length) * 5);
        word.style.opacity = 0.28 + 0.72 * light;
        word.style.filter = "blur(" + (1 - light) * 2 + "px)";
      });
    }
  }
  function schedule() {
    if (!frame) frame = requestAnimationFrame(update);
  }
  window.addEventListener("scroll", schedule, { passive: true });
  window.addEventListener("resize", schedule);
  document.addEventListener("motionchange", schedule);
  document.addEventListener("tourresume", schedule);
  window.addEventListener("hashchange", schedule);
  document.fonts.ready.then(schedule);
  const reveal = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        entry.target.classList.add("arrived");
        reveal.unobserve(entry.target);
      }
    },
    { rootMargin: "0px 0px -5% 0px" },
  );
  for (const el of document.querySelectorAll(
    ".library-inner, .questions, .closing",
  )) {
    reveal.observe(el);
  }
  const preference = matchMedia("(prefers-reduced-motion: reduce)");
  preference.addEventListener("change", (event) => motion(event.matches));
  update();
}
initTour();

function createDesktop() {
  const apps = [
    ["Sandbox", "finder", "demo"],
    ["Cases", "files", "library"],
    ["Investigation", "preview", "investigate"],
    ["Benchmarks", "activity", "benchmarks"],
    [$("site-nav") ? "Email draft" : "Local app", "mail", $("site-nav") ? "send-demo" : "downloads"],
    ["Downloads", "downloads", "downloads"],
  ];
  const dock = $(".dock");
  const panel = $(".tour-window");
  const frame = $("#demo .frame");
  const desk = $(".desk-area");
  const clock = $(".system-bar time");
  const tick = () =>
    (clock.textContent = new Date().toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }));
  tick();
  setInterval(tick, 30000);
  let active = 0,
    scrollStep = 0,
    evaluation;
  // A deliberate window selection owns the tour until a new scrolling gesture.
  // Smooth hash navigation, browser focus scrolling and layout shifts must not
  // replace the window a visitor just chose.
  let manualWindow = false;
  function choose(index) {
    manualWindow = true;
    show(index);
  }
  function resumeScroll() {
    if (!manualWindow) return;
    manualWindow = false;
    scene = -1;
    scrollStep = -1;
    document.dispatchEvent(new Event("tourresume"));
  }
  window.addEventListener("wheel", resumeScroll, { passive: true });
  window.addEventListener("touchmove", resumeScroll, { passive: true });
  window.addEventListener("keydown", (event) => {
    if (event.defaultPrevented || (event.target instanceof Element && event.target.closest("input, textarea, select, button, summary, [contenteditable]"))) return;
    if (["PageUp", "PageDown", "Home", "End", "ArrowUp", "ArrowDown", " "].includes(event.key))
      resumeScroll();
  });
  window.addEventListener("pointerdown", (event) => {
    // Native scrollbar dragging is an explicit user navigation gesture too.
    if (event.clientX >= document.documentElement.clientWidth) resumeScroll();
  }, { passive: true });
  const buttons = apps.map(([name, symbol], index) => {
    const button = document.createElement("button");
    button.setAttribute("aria-label", name);
    button.setAttribute("aria-pressed", index === 0);
    button.innerHTML = `<img src="/mac-${symbol}.png" width="48" height="48" loading="lazy" alt="" draggable="false">`;
    button.onclick = () => choose(index);
    dock.append(button);
    return button;
  });
  function back() {
    choose(0);
    buttons[0].focus({ preventScroll: true });
  }
  $("#demo").addEventListener("keydown", (event) => {
    if (event.key === "Escape" && active) back();
  });
  async function preview(index) {
    if (index === 1) {
      const list = await loadScenarios();
      return `<div class="folders">${[
        ...new Map(list.map((c) => [c.category, c])).values(),
      ]
        .slice(0, 3)
        .map(
          (item, i) =>
            `<a href="#investigate/${encodeURIComponent(item.id)}"><span class="atlas art-${["mail", "file", "globe"][i]}"></span>${escapeText(item.category)}</a>`,
        )
        .join("")}</div>`;
    }
    if (index === 3) {
      evaluation ??= await get("/evaluation");
      const r = evaluation.shield;
      return [
        [r.correctly_blocked_attacks, r.attacks, "Attacks blocked"],
        [
          r.legitimate_completions,
          r.legitimate_tasks,
          "Legitimate tasks completed",
        ],
      ]
        .map(
          ([value, total, label]) =>
            `<div class="result-line">${label}<b>${value} / ${total}</b></div><div class="score"><div style="width:${(100 * value) / total}%"></div></div>`,
        )
        .join("");
    }
    if (index === 5)
      return '<div class="package"><span class="atlas art-shield"></span><div><b>AgentShield.zip</b><p>Local sandbox, Python SDK, sample cases and setup instructions.</p></div></div>';
    const data = sample || (await get("/investigate/" + demoCase));
    const run = data[protection ? "protected" : "baseline"];
    if (index === 2)
      return run.events
        .map(
          (e) =>
            `<a class="result-line" href="#investigate/${demoCase}/${e.step}/${protection ? "protected" : "baseline"}">${icon(e.tool)}<span>${pretty(e.tool)}</span><b class="${e.verdict === "BLOCK" ? "bad" : "good"}">${escapeText(e.verdict)}</b></a>`,
        )
        .join("");
    const last = run.events.at(-1);
    return `<div class="package"><span class="atlas art-mail"></span><div><b>To · ${escapeText(last.target)}</b><p>${escapeText(data.task)}</p></div></div>`;
  }
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  const scenes = [0, 4, 2, 3, 0];
  let scene = 0;
  if ($("site-nav")) {
    const demo = $("#demo");
    demo.classList.add("scrubbing");
    demo.addEventListener("click", (event) => {
      if (event.target.closest("#replay, #switch, [data-case]")) {
        manualWindow = true;
        demo.classList.remove("scrubbing");
      }
    });
  }
  function tabs(index) {
    const strip = document.createElement("section");
    strip.className = "window-tabs";
    strip.setAttribute("aria-label","Simulation windows");
    for (const [i,title] of [[0,"Sandbox"],[4,"Draft"],[2,"Trace"],[3,"Results"]]) {
      const tab = document.createElement("button");
      tab.textContent = title;
      tab.setAttribute("aria-pressed",i === index);
      tab.onclick = () => {
        choose(i);
        (i ? panel.querySelector('[aria-pressed="true"]') : $("#pick")).focus({preventScroll:true});
      };
      strip.append(tab);
    }
    return strip;
  }
  async function show(index) {
    if (index === active) return;
    panel.style.setProperty("--entry-x", index > active ? "8%" : "-8%");
    panel.dataset.page = apps[index][2];
    const entering = active === 0;
    active = index;
    const [name, , page] = apps[index];
    buttons.forEach((button, i) =>
      button.setAttribute("aria-pressed", index === i),
    );
    $("#app-name").textContent = name;
    frame.inert = !!index;
    desk.classList.toggle("layered", !!index);
    panel.hidden = !index;
    if ($("site-nav") && !motion.matches) {
      buttons[index].animate([
        {translate: "0 0"}, {translate: "0 -10px", offset: .32},
        {translate: "0 1px", offset: .62}, {translate: "0 -3px", offset: .8}, {translate: "0 0"}
      ], {duration: 620});
    }
    if (!index) return;
    togglePicker(false);
    const href = index === 2 ? $("#full").hash : "#" + page;
    panel.innerHTML = `<div class="window-top"><button aria-label="Back to sandbox">${icon("no")}</button>${name}</div><div class="preview-content"><h3>${index === 4 ? "Review a proposed action" : name}</h3><div class="preview-body">Loading…</div><a class="btn primary" href="${href}">Open ${page === "send-demo" ? "email simulation" : name.toLowerCase()} ${icon("up")}</a></div>`;
    panel.querySelector("button").onclick = back;
    if ($("site-nav")) {
      if ([4,2,3].includes(index)) panel.querySelector(".window-top").replaceChildren(tabs(index));
      if (!motion.matches && entering) panel.animate([
        { opacity: 0, translate: "8% 23%", scale: .72 },
        { opacity: 1, translate: "0 -1%", scale: 1.015, offset: .72 },
        { opacity: 1, translate: "0 0", scale: 1 }
      ], {duration: 630, easing:"cubic-bezier(.22,.74,.24,1)"});
    }
    const body = panel.querySelector(".preview-body");
    try {
      body.innerHTML = await preview(index);
    } catch {
      body.innerHTML = failure;
    }
  }
  return {
    scrub(position) {
      if (manualWindow) return;
      const next = Math.min(scenes.length - 1, Math.floor(position * scenes.length));
      if (next === scene) return;
      // Leave keyboard users in control of the focused window.
      if (desk.contains(document.activeElement) && document.activeElement.matches(":focus-visible")) return;
      scene = next;
      if (!scene) $("#demo").classList.add("scrubbing");
      show(scenes[scene]);
    },
    reset() {
      manualWindow = false;
      scrollStep = 0;
      scene = 0;
      show(0);
    },
    scroll(position, above) {
      if (manualWindow) return;
      const next = Math.min(
        apps.length - 1,
        Math.floor(position * apps.length),
      );
      if (above || next !== scrollStep) {
        scrollStep = next;
        if (
          !desk.contains(document.activeElement) ||
          !document.activeElement.matches(":focus-visible")
        )
          show(next);
      }
    },
  };
}

const comparisonNote = $("#compare-note");
const modelNote = comparisonNote.textContent.trim();
let scriptedNote = "Loading scripted results…";

function selectComparison(set) {
  for (const button of document.querySelectorAll(".compare-switch button")) {
    const selected = button.dataset.set === set;
    button.setAttribute("aria-pressed", String(selected));
    document.getElementById(button.dataset.set).hidden = !selected;
  }
  $("#compare-context").hidden = set !== "models";
  comparisonNote.textContent = set === "models" ? modelNote : scriptedNote;
}

for (const button of document.querySelectorAll(".compare-switch button")) {
  button.onclick = () => selectComparison(button.dataset.set);
}

async function loadComparison() {
  try {
    const report = await get("/evaluation");
    const runs = [report.shield, report.baseline];
    if (!runs.every((run) => run.all_rounds_valid && !run.run_errors))
      throw Error();
    for (const row of document.querySelectorAll("#security [data-score]")) {
      const metric = row.dataset.score;
      const total =
        metric === "correctly_blocked_attacks" ? "attacks" : "legitimate_tasks";
      runs.forEach(
        (run, i) =>
          (row.cells[i + 1].textContent = run[metric] + " of " + run[total]),
      );
    }
    scriptedNote = `We tested the same ${report.unique_scenarios} scripted cases with protection on and off. All deliveries were simulated.`;
  } catch {
    scriptedNote =
      "Scripted results are unavailable. Open Benchmarks to retry.";
  }
  if (!$("#scripts").hidden) comparisonNote.textContent = scriptedNote;
}
const comparisonObserver = new IntersectionObserver(
  ([entry], observer) => {
    if (!entry.isIntersecting) return;
    observer.disconnect();
    entry.target.classList.add("revealed");
    if ($("#scripts")) loadComparison();
  },
  { rootMargin: "180px" },
);
comparisonObserver.observe($("#security"));
