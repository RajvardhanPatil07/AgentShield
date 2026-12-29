import "./tour.css";

const seen = new Set();
let running;

export function startTour(name, steps, replay = false) {
  const key = "agentshield:tour:v1:" + name;
  if (!replay) {
    if (seen.has(key)) return;
    try {
      if (localStorage.getItem(key)) return;
    } catch {}
  }
  const visible = steps.filter(([selector]) => document.querySelector(selector)?.getClientRects().length);
  if (!visible.length) return;
  running?.();
  const dialog = document.createElement("dialog");
  dialog.className = "as-tour";
  dialog.id = "guided-tour";
  dialog.setAttribute("aria-labelledby", "tour-title");
  dialog.setAttribute("aria-describedby", "tour-text");
  dialog.innerHTML = `
    <i aria-hidden="true"></i>
    <section>
      <output></output>
      <h2 id="tour-title" tabindex="-1"></h2>
      <p id="tour-text"></p>
      <nav aria-label="Tour controls">
        <button type="button">Skip tour</button>
        <button type="button">Back</button>
        <button type="button" class="primary">Next</button>
      </nav>
    </section>`;
  const [ring, card] = dialog.children;
  const [skip, back, next] = dialog.querySelectorAll("button");
  const title = dialog.querySelector("h2");
  const previous = document.activeElement;
  const observer = new ResizeObserver(() => {
    if (dialog.open) position();
  });
  // Device rows and alerts are replaced on each portal refresh.
  const updates = new MutationObserver(() => {
    if (dialog.open && !target?.isConnected) position();
  });
  let index = 0, target;
  const events = new AbortController();
  function close() {
    if (!dialog.open) return;
    observer.disconnect();
    updates.disconnect();
    events.abort();
    dialog.close();
    dialog.remove();
    running = undefined;
    if (previous?.isConnected) previous.focus({ preventScroll: true });
  }
  function finish() {
    seen.add(key);
    try { localStorage.setItem(key, "done"); } catch {}
    close();
  }
  function position() {
    if (!target?.isConnected) target = document.querySelector(visible[index][0]);
    if (!target?.getClientRects().length) return close();
    const rect = target.getBoundingClientRect();
    const width = card.offsetWidth;
    const gap = 18;
    const margin = 12;
    const below = innerHeight - rect.bottom;
    const above = rect.top;
    const room = Math.max(above, below) - gap - margin;
    const right = innerWidth - rect.right;
    const beside = room < card.scrollHeight && Math.max(right, rect.left) >= width + gap + margin;
    card.style.maxHeight = beside ? "" : Math.max(0, room) + "px";
    const height = card.offsetHeight;
    const left = beside
      ? (right > rect.left ? rect.right + gap : rect.left - width - gap)
      : rect.left + (rect.width - width) / 2;
    const top = beside
      ? rect.top + (rect.height - height) / 2
      : below >= height + gap + margin || below >= above ? rect.bottom + gap : above - height - gap;
    const clamp = (value, limit) => Math.max(margin, Math.min(limit - margin, value));
    card.style.left = clamp(left, innerWidth - width) + "px";
    card.style.top = clamp(top, innerHeight - height) + "px";
    Object.assign(ring.style, {
      left: rect.left - 5 + "px", top: rect.top - 5 + "px",
      width: rect.width + 10 + "px", height: rect.height + 10 + "px",
    });
  }
  function show() {
    const [selector, heading, description] = visible[index];
    target = document.querySelector(selector);
    if (!target) return close();
    dialog.querySelector("output").textContent = "AgentShield  ·  " + (index + 1) + " of " + visible.length;
    title.textContent = heading;
    dialog.querySelector("p").textContent = description;
    back.hidden = index === 0;
    next.textContent = index === visible.length - 1 ? "Finish tour" : "Next";
    card.scrollTop = 0;
    dialog.querySelector("p").scrollTop = 0;
    reveal();
    title.focus({ preventScroll: true });
  }
  function reveal() {
    if (!target?.isConnected) return position();
    card.style.maxHeight = "";
    target.scrollIntoView({ block: "center", inline: "nearest", behavior: "instant" });
    const rect = target.getBoundingClientRect();
    if (Math.max(rect.top, innerHeight - rect.bottom) < card.offsetHeight + 30) {
      const header = target.closest(".core")?.querySelector(".top");
      const margin = target.style.scrollMarginTop;
      target.style.scrollMarginTop = ((header?.getBoundingClientRect().bottom || 0) + 12) + "px";
      target.scrollIntoView({ block: "start", behavior: "instant" });
      target.style.scrollMarginTop = margin;
    }
    position();
  }
  skip.onclick = finish;
  back.onclick = () => { index--; show(); };
  next.onclick = () => {
    if (index === visible.length - 1) finish();
    else { index++; show(); }
  };
  dialog.oncancel = (e) => { e.preventDefault(); finish(); };
  dialog.onkeydown = (e) => {
    if (e.key === "ArrowRight") next.click();
    if (e.key === "ArrowLeft" && index) back.click();
  };
  document.body.append(dialog);
  dialog.showModal();
  observer.observe(card);
  const workspace = document.getElementById("workspace");
  if (workspace) updates.observe(workspace, { childList: true, subtree: true });
  running = close;
  show();
  const options = { signal: events.signal, capture: true };
  window.addEventListener("resize", reveal, options);
  window.addEventListener("scroll", position, options);
  window.addEventListener("hashchange", close, options);
  return close;
}
