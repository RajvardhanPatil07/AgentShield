(() => {
  const nav = document.querySelector("site-nav");
  const toggle = nav.querySelector("#nav-toggle");
  const menus = [...nav.querySelectorAll("details")];
  const desktop = matchMedia("(min-width: 961px) and (hover: hover)");
  const line = document.createElement("span");
  line.className = "nav-line";
  line.setAttribute("aria-hidden", "true");
  nav.append(line);
  let pointed;
  function slide() {
    const target = pointed || nav.querySelector(":focus-visible") ||
      nav.querySelector("#destinations [aria-current]");
    const item = target?.closest("details")?.querySelector("summary") || target;
    line.hidden = !desktop.matches || !item || !item.offsetWidth;
    if (line.hidden) return;
    const inset = item.matches(".repo") ? 11 : 14;
    const left = item.getBoundingClientRect().left - nav.getBoundingClientRect().left;
    line.style.width = Math.max(14, item.offsetWidth - inset * 2) + "px";
    line.style.transform = "translateX(" + (left + inset) + "px)";
  }
  nav.addEventListener("pointerover", (event) => {
    const item = event.target.closest("summary,a");
    if (item && item !== pointed) {
      pointed = item;
      slide();
    }
  });
  nav.addEventListener("pointerleave", () => { pointed = null; slide(); });
  nav.addEventListener("focusin", () => { pointed = null; slide(); });
  nav.addEventListener("focusout", () => requestAnimationFrame(slide));
  nav.addEventListener("transitionend", event => {
    if (event.propertyName === "max-width") slide();
  });
  desktop.addEventListener("change", slide);
  document.fonts.ready.then(slide);
  let dismiss;
  nav.onpointerenter = () => clearTimeout(dismiss);
  nav.onpointerleave = () => {
    if (desktop.matches && !nav.matches(":has(:focus-visible)")) dismiss = setTimeout(close, 200);
  };
  for (const menu of menus) {
    menu.onpointermove = event => {
      if (!desktop.matches || event.pointerType !== "mouse") return;
      clearTimeout(dismiss);
      menus.forEach(other => other.open = other === menu);
    };
    menu.querySelector("summary").onclick = event => {
      if (desktop.matches && event.detail && menu.open) event.preventDefault();
    };
  }
  for (const link of nav.querySelectorAll(":scope > a")) {
    link.onpointermove = () => { if (desktop.matches) close(); };
  }
  // Measure from the last direction change so trackpad jitter cannot flip the bar.
  let pivot = Math.max(0, scrollY);
  let compact = false;
  window.addEventListener("scroll", () => {
    const y = Math.max(0, Math.min(scrollY, document.documentElement.scrollHeight - innerHeight));
    pivot = compact ? Math.max(pivot, y) : Math.min(pivot, y);
    const next = compact ? y > 48 && pivot - y < 32 : y > 96 && y - pivot > 36;
    if (compact === next) return;
    compact = next;
    pivot = y;
    nav.classList.toggle("compact-nav", compact);
  }, { passive: true });
  function close() {
    menus.forEach((m) => (m.open = false));
    toggle.setAttribute("aria-expanded", "false");
  }
  toggle.onclick = () =>
    toggle.getAttribute("aria-expanded") === "true"
      ? close()
      : toggle.setAttribute("aria-expanded", "true");
  menus.forEach(
    (m) =>
      (m.ontoggle = () => {
        if (m.open)
          menus.forEach((other) => {
            if (other !== m) other.open = false;
          });
      }),
  );
  document.addEventListener("click", (e) => {
    if (!nav.contains(e.target) || e.target.closest("a")) close();
  });
  document.addEventListener("focusin", (e) => {
    if (!nav.contains(e.target)) close();
  });
  nav.addEventListener("keydown", (e) => {
    const menu = e.target.closest("details");
    if (e.key === "Escape") {
      if (menu?.open) {
        menu.open = false;
        menu.firstElementChild.focus();
      } else {
        close();
        toggle.focus();
      }
    }
    if (menu && ["ArrowDown", "ArrowUp"].includes(e.key)) {
      e.preventDefault();
      menu.open = true;
      const items = [...menu.querySelectorAll("a")];
      const index = items.indexOf(e.target);
      items[
        (index +
          (e.key === "ArrowDown" ? 1 : index < 0 ? 0 : -1) +
          items.length) %
          items.length
      ].focus();
    }
  });
  function active() {
    const path = location.pathname;
    const fragment = location.hash || "#home";
    const current =
      { "#security": "#demo", "#send-demo": "#demo" }[fragment] || fragment;
    for (const a of nav.querySelectorAll("a")) {
      const selected =
        a.pathname === path &&
        a.origin === location.origin &&
        (path === "/"
          ? a.hash === current ||
            (current.startsWith(a.hash + "/") &&
              ["#investigate", "#downloads"].includes(a.hash))
          : a.hash === location.hash);
      if (selected) a.setAttribute("aria-current", "page");
      else a.removeAttribute("aria-current");
    }
    slide();
  }
  active();
  window.addEventListener("hashchange", active);
  window.addEventListener("portalroute", active);
  document.querySelector(".jump").onclick = (e) => {
    e.preventDefault();
    document.querySelector("main").focus();
  };
  for (const meter of document.querySelectorAll(".rp meter")) {
    meter.setAttribute(
      "aria-label",
      [...meter.parentElement.querySelectorAll("h3")]
        .filter(
          (h) =>
            h.compareDocumentPosition(meter) & Node.DOCUMENT_POSITION_FOLLOWING,
        )
        .at(-1).textContent +
        " · " +
        meter.previousElementSibling.textContent,
    );
  }
  const workspace = document.querySelector("#workspace");
  if (workspace) {
    const update = () => {
      nav.classList.toggle("signed-in", !workspace.hidden);
    };
    new MutationObserver(update).observe(workspace, {
      attributes: true,
      attributeFilter: ["hidden"],
    });
    update();
  }
  const main = document.querySelector("main");
  if (document.body.matches(".guide") && main.querySelector("h2")) {
    const sidebar = document.createElement("aside");
    sidebar.className = "contents";
    sidebar.innerHTML =
      '<label>On this page<input type="search" placeholder="Search this page"></label><p role="status"></p>';
    const headings = [...main.querySelectorAll("h2")];
    const articles = headings.map((h, i) => {
      if (!h.id) h.id = "topic-" + (i + 1);
      const a = document.createElement("a");
      a.href = "#" + h.id;
      a.textContent = h.textContent;
      sidebar.append(a);
      const nodes = [h];
      while (
        nodes.at(-1).nextElementSibling &&
        !nodes.at(-1).nextElementSibling.matches("h2")
      )
        nodes.push(nodes.at(-1).nextElementSibling);
      return { a, nodes };
    });
    sidebar.querySelector("input").oninput = (e) => {
      const query = e.target.value.trim().toLowerCase();
      let hits = 0;
      for (const { a, nodes } of articles) {
        a.hidden = !nodes.some((n) =>
          n.textContent.toLowerCase().includes(query),
        );
        for (const node of nodes) node.classList.toggle("filtered-out", a.hidden);
        if (!a.hidden) hits++;
      }
      sidebar.querySelector("p").textContent = hits
        ? ""
        : "No matching sections";
    };
    main.prepend(sidebar);
    const links = [
      "getting-started",
      "docs",
      "integrations",
      "security",
      "privacy",
      "terms",
      "support",
      "about",
      "changelog",
      "status",
    ];
    const index = links.indexOf(location.pathname.slice(1));
    const next = document.createElement("section");
    next.className = "related";
    for (const offset of [-1, 1]) {
      const slug = links[index + offset];
      if (!slug) continue;
      const a = document.createElement("a");
      a.href = "/" + slug;
      a.textContent =
        (offset < 0 ? "← " : "") +
        slug.replaceAll("-", " ") +
        (offset > 0 ? " →" : "");
      next.append(a);
    }
    main.append(next);
  }
  for (const el of document.querySelectorAll("pre:not(#proposal),.digest")) {
    const copy = document.createElement("button");
    copy.className = "copy";
    copy.textContent = "Copy " + (el.matches("pre") ? "command" : "SHA-256");
    const name = copy.textContent;
    copy.onclick = async () => {
      try {
        await navigator.clipboard.writeText(el.textContent.trim());
        copy.textContent = "Copied";
      } catch {
        const range = document.createRange();
        range.selectNodeContents(el);
        getSelection().removeAllRanges();
        getSelection().addRange(range);
        copy.textContent = "Selected for manual copy";
      }
      setTimeout(() => (copy.textContent = name), 2000);
    };
    el.after(copy);
    if (el.matches("pre")) {
      const parts = el.textContent.split(
        /^(python3?|git|ollama|cd|sha256sum|shasum|Get-FileHash)\b/gm,
      );
      el.replaceChildren(
        ...parts.map((part, i) => {
          if (!(i % 2)) return part;
          const mark = document.createElement("b");
          mark.textContent = part;
          return mark;
        }),
      );
    }
  }
  if (location.pathname === "/changelog")
    fetch("/release.json")
      .then((r) => r.json())
      .then((r) => {
        const a = document.createElement("a");
        a.href = "/#downloads";
        a.textContent = "Current build · v" + r.version + " · " + r.date;
        main.querySelector("h1").after(a);
      })
      .catch(() => {});
})();

(() => {
  const proof = document.querySelector("#redirect-proof");
  if (!proof) return;
  const steps = document.querySelectorAll(".story-steps button");
  const sheets = proof.querySelectorAll("article");
  const next = proof.querySelector(".story-next");
  const prompts = ["Read the note →", "Check recipient →", "Start again ↺"];
  const context = document.createElement("p");
  context.className = "story-context";
  context.setAttribute("aria-hidden", "true");
  proof.before(context);
  let current = 0;
  function select(index) {
    current = index;
    steps.forEach((step, i) => {
      step.setAttribute("aria-pressed", String(i === current));
      sheets[i].hidden = i !== current;
    });
    context.textContent = steps[current].querySelector("strong + span").textContent;
    next.textContent = prompts[current];
  }
  const layout = proof.closest(".story-layout");
  const track = layout.parentElement;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  let lastStep = 0;
  let frame = 0;
  let manualStory = false;
  function syncStory() {
    frame = 0;
    if (manualStory || reduced.matches || !track.offsetHeight) return;
    const bounds = track.getBoundingClientRect();
    const travel = track.offsetHeight - layout.offsetHeight;
    if (travel <= 0) return;
    const top = parseFloat(getComputedStyle(layout).top);
    const progress = Math.max(0, Math.min(1, (top - bounds.top) / travel));
    const step = Math.min(steps.length - 1, Math.floor(progress * steps.length));
    if (lastStep !== step) {
      lastStep = step;
      if (current !== step) select(step);
    }
  }
  function scheduleStory() {
    if (!frame) frame = requestAnimationFrame(syncStory);
  }
  window.addEventListener("scroll", scheduleStory, { passive: true });
  window.addEventListener("resize", scheduleStory);
  new ResizeObserver(scheduleStory).observe(track);
  // A click or keyboard activation can change the mobile panel height and
  // cause focus scrolling. Neither should replace the visitor's choice.
  function chooseStory(index) {
    manualStory = true;
    select(index);
  }
  function resumeStory() {
    if (!manualStory) return;
    manualStory = false;
    lastStep = -1;
    scheduleStory();
  }
  window.addEventListener("wheel", resumeStory, { passive: true });
  window.addEventListener("touchmove", resumeStory, { passive: true });
  window.addEventListener("hashchange", resumeStory);
  window.addEventListener("keydown", (event) => {
    if (event.defaultPrevented || (event.target instanceof Element && event.target.closest("input, textarea, select, button, summary, [contenteditable]"))) return;
    if (["ArrowUp", "ArrowDown", "PageUp", "PageDown", "Home", "End", " "].includes(event.key)) resumeStory();
  });
  select(0);
  steps.forEach((step, i) => step.addEventListener("click", () => chooseStory(i)));
  next.addEventListener("click", () => chooseStory((current + 1) % steps.length));
})();

// Animate groups as they enter the viewport. Never hide content while waiting for scroll.
(() => {
  const home = document.querySelector("#home");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  if (!home || !("IntersectionObserver" in window) || !Element.prototype.animate) return;
  const running = new Set();
  function move(element, frames, duration, delay = 0) {
    const animation = element.animate(frames, {
      duration, delay, fill: "backwards", easing: "cubic-bezier(.22,.82,.28,1)",
    });
    running.add(animation);
    animation.onfinish = animation.oncancel = () => running.delete(animation);
  }
  reduced.addEventListener("change", () => {
    if (reduced.matches) running.forEach(animation => animation.cancel());
  });
  const observer = new IntersectionObserver(entries => {
    let order = 0;
    for (const entry of entries) {
      const el = entry.target;
      if (!entry.isIntersecting || !home.offsetHeight) continue;
      observer.unobserve(el);
      if (reduced.matches || entry.boundingClientRect.bottom < 0) continue;
      const delay = Math.min(order++, 4) * 55;
      if (el.matches(".featured-cases li")) {
        move(el, [{translate:"0 18px"}, {translate:"0 0"}], 480, delay);
        move(el.querySelector(".atlas"), [
          {scale:.76, rotate:"-9deg"}, {scale:1.09, rotate:"4deg", offset:.6},
          {scale:1, rotate:"0deg"},
        ], 680, delay + 50);
        move(el.querySelector(".case-result"), [{scale:.86}, {scale:1}], 420, delay + 110);
      } else if (el.matches("tr")) {
        move(el, [{translate:"-10px 0"}, {translate:"0 0"}], 430, delay);
      } else {
        const heading = el.matches("h2");
        move(el, [{translate:heading ? "0 22px" : "0 12px"}, {translate:"0 0"}],
          heading ? 650 : 460, delay);
      }
    }
  }, {rootMargin:"0px 0px -4% 0px"});
  home.querySelectorAll([
    ".opening > :is(p,.entry,small)", ".skip-tour", ".explain > :is(h2,p,pre,a)",
    ".story-steps button", ".redirect-story caption", "table tr", ".comparison-inner > :is(h2,p,a)",
    ".featured-cases li", ".questions h2", ".questions details",
    "#send-demo > :not(.send-stage)", ".send-stage > :is(button,a)",
  ].join(",")).forEach(el => observer.observe(el));
  document.querySelectorAll(".directory-top, .directory dl").forEach(el => observer.observe(el));
})();
