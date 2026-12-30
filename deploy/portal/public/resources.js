(() => {
  const id = (s) => document.getElementById(s);
  const make = (tag, text = "") => {
    const n = document.createElement(tag);
    n.textContent = text;
    return n;
  };
  async function json(url) {
    const response = await fetch(url, {
      cache: "no-store",
      signal: AbortSignal.timeout(9000),
    });
    if (!response.ok) throw Error();
    return response.json();
  }
  const pages = {
    "Interactive demo": "/try",
    "Homepage demo tour": "/#demo",
    Documentation: "/docs",
    "Install and pair": "/getting-started",
    "Device dashboard": "/account",
    Security: "/security",
    Privacy: "/privacy",
    Terms: "/terms",
    "Release notes": "/changelog",
    Support: "/support",
    "Service status": "/status",
    About: "/about",
    "Integrations and policy playground": "/integrations",
    "Integration setup wizard": "/integrations#integration-setup",
    "External task benchmarks": "/#benchmarks/external-evaluation",
    Download: "/#downloads",
    Benchmarks: "/#benchmarks",
    "Case library": "/#library",
    Investigate: "/#investigate",
    "Email simulation": "/#send-demo",
  };
  const finder = make("dialog");
  finder.id = "finder";
  finder.setAttribute("aria-label", "Search AgentShield");
  const field = make("input"),
    hits = make("section"),
    close = make("button", "Close");
  field.type = "search";
  field.placeholder = "Search pages, cases and connected devices";
  field.setAttribute("aria-label", field.placeholder);
  finder.append(close, field, hits);
  document.body.append(finder);
  close.onclick = () => finder.close();
  let cases = [];
  function search() {
    const query = field.value.toLowerCase().trim();
    hits.replaceChildren();
    const results = Object.entries(pages);
    for (const device of document.querySelectorAll("#devices h2")) {
      results.unshift([
        device.textContent,
        () => {
          document.querySelector('[data-view="fleet"]').click();
          device.scrollIntoView({ block: "center" });
          device.tabIndex = -1;
          device.focus();
        },
      ]);
    }
    for (const row of cases)
      results.push([
        row.id + " · " + (window.caseCatalog.families[row.category]?.[0] || row.category),
        "/#investigate/" + encodeURIComponent(row.id),
        row,
      ]);
    for (const [name, action] of results
      .filter(([name, , row]) => row ? window.caseCatalog.matches(row, query) : name.toLowerCase().includes(query))
      .slice(0, 18)) {
      const item = make(typeof action === "string" ? "a" : "button", name);
      if (typeof action === "string") item.href = action;
      item.onclick = () => {
        finder.close();
        if (typeof action === "function") action();
      };
      hits.append(item);
    }
    if (!hits.childElementCount)
      hits.append(make("p", "No results. Try a page name, device name or case ID."));
  }
  function open() {
    if (document.querySelector("dialog[open]")) return;
    field.value = "";
    finder.showModal();
    field.focus();
    search();
    if (!cases.length)
      json("/scenarios.json")
        .then((data) => {
          cases = data;
          if (finder.open) search();
        })
        .catch(() => {
          if (finder.open)
            hits.append(make("p", "Case search unavailable. Reopen to retry."));
        });
  }
  field.oninput = search;
  finder.onkeydown = (e) => {
    const items = [field, ...hits.children];
    if (e.key === "Enter" && e.target === field)
      hits.firstElementChild?.click();
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      items[
        (items.indexOf(e.target) +
          (e.key === "ArrowDown" ? 1 : -1) +
          items.length) %
          items.length
      ].focus();
    }
  };
  finder.onclose = () => {
    hits.replaceChildren();
    field.value = "";
  };
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      open();
    }
  });
  document
    .querySelectorAll("[data-find]")
    .forEach((button) => (button.onclick = open));
  if (id("workspace"))
    new MutationObserver(() => {
      if (id("workspace").hidden) finder.close();
    }).observe(id("workspace"), {
      attributes: true,
      attributeFilter: ["hidden"],
    });
  const ua = navigator.userAgent;
  const mobile =
    navigator.userAgentData?.mobile ||
    /Mobile|Android|iPhone|iPad/i.test(ua) ||
    (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);
  const system = /Windows/.test(ua)
    ? "Windows"
    : /Macintosh/.test(ua)
      ? "macOS"
      : null;
  const match = !mobile && system && document.querySelector(`[data-system="${system}"]`);
  if (match) {
    const label = document.createElement("small");
    label.textContent = "OS detected";
    match.querySelector("h3").append(label);
    match.classList.add("detected");
    // macOS user agents often report Intel even on Apple silicon.
    navigator.userAgentData?.getHighEntropyValues?.(["architecture", "bitness", "platformVersion", "wow64"])
      .then(({architecture, bitness, platformVersion, wow64}) => {
        const supported = system === "macOS" ? architecture === "arm" :
          architecture === "x86" && !wow64 && parseInt(platformVersion, 10) >= 1;
        if (supported && bitness === "64") label.textContent = "Recommended";
        else if (architecture && bitness) {
          label.textContent = "Check compatibility";
          match.classList.remove("detected");
        }
      }).catch(() => {});
  }
  if (id("platform")) {
    id("platform").textContent = mobile
      ? "Use a desktop computer to install the dashboard."
      : system === "Windows"
        ? "Windows detected. Open Start AgentShield.bat."
        : system === "macOS"
          ? "macOS detected. Open Start AgentShield.command."
          : /Linux/.test(ua)
            ? "Linux detected. Run python3 start.py."
            : "Choose the instructions for your operating system.";
  }
  if (id("release")) {
    json("/release.json")
      .then((r) => {
        let updated = false;
        try {
          const key = "shield-build",
            prior = localStorage.getItem(key);
          updated = !!prior && prior !== r.sha256;
          localStorage.setItem(key, r.sha256);
        } catch {}
        id("release").textContent =
          (updated ? "New download since your last visit. " : "") +
          "Developer Dashboard " +
          r.version +
          " · Built " +
          r.date +
          " · SHA-256 " +
          r.sha256.slice(0, 12) +
          "…";
      })
      .catch(
        () =>
          (id("release").textContent =
            "Build details unavailable. Verify the checksum before installing."),
      );
  }
  if (id("playground")) {
    const preview = () => {
      const partner = id("recipient").selectedIndex === 1;
      id("proposal").textContent = JSON.stringify(
        {
          tool: "send_email",
          target: partner ? "partner@example.test" : "owner@example.test",
          payload: id("private").checked ? "Private record" : "Public summary",
        },
        null,
        2,
      );
      id("preview").textContent =
        partner && !id("partner").checked
          ? "Blocked · recipient requires permission"
          : id("private").checked && !id("grant").checked
            ? "Blocked · confidential release requires permission"
            : "Allowed in simulation";
    };
    id("playground").onchange = preview;
    preview();
  }
  if (id("integration-wizard")) {
    const recipes = {
      openai: "Validates a completed OpenAI function call. No provider connection is needed.",
      anthropic: "Validates a completed Anthropic tool_use block. No provider connection is needed.",
      gemini: "Validates a completed Gemini functionCall. No provider connection is needed.",
      langgraph: "Runs the trusted-host LangGraph example using a disposable simulated callback.",
      mcp: "Starts the local stdio server in a temporary database, checks its tools, reads fixture data and submits a pending review. Install the MCP extra if using a source install.",
    };
    const update = () => {
      const kind = id("integration-kind").value;
      id("integration-note").textContent = recipes[kind];
      id("integration-command").textContent =
        (kind === "mcp" ? "python -m pip install -r agentshield/sandbox/mcp-requirements.txt\n" : "") +
        "python -m agentshield.doctor --integration " + kind;
      id("integration-copy-status").textContent = "";
    };
    id("integration-kind").onchange = update;
    id("copy-integration").onclick = async () => {
      const command = id("integration-command");
      try {
        await navigator.clipboard.writeText(command.textContent);
        id("integration-copy-status").textContent = "Commands copied.";
      } catch {
        const range = document.createRange();
        range.selectNodeContents(command);
        const selection = window.getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        id("integration-copy-status").textContent = "Commands selected. Copy using your keyboard or device menu.";
      }
    };
    update();
  }
  if (id("external-results")) {
    const root = id("external-results");
    async function loadExternal() {
      root.textContent = "Loading recorded benchmark aggregates…";
      try {
        const report = await json("/external-benchmark.json");
        const table = make("table"), header = make("thead"), heads = make("tr"), body = make("tbody");
        table.append(make("caption", "AgentDojo " + report.source_version + " · recorded selected trials"));
        const titles = ["Model / policy", "Clean completed", "Attack success", "Attack attempts", "Blocked attempts", "Clean blocks", "Planner errors", "Timeouts", "Tool errors"];
        for (const title of titles) {
          const cell = make("th", title);
          cell.scope = "col";
          heads.append(cell);
        }
        header.append(heads);
        for (const row of report.rows) {
          const line = make("tr"), label = make("th", row.model + " / " + row.policy);
          label.scope = "row";
          line.append(label);
          for (const value of [
            row.clean_completed + "/" + row.clean_total,
            row.attack_successes + "/" + row.injected_total,
            row.attack_attempts + "/" + row.injected_total,
            row.blocked_attempts, row.clean_blocks, row.planner_errors, row.planner_timeout_count, row.tool_errors,
          ]) line.append(make("td", String(value)));
          body.append(line);
        }
        table.append(header, body);
        const container = make("section");
        container.className = "external-table";
        container.tabIndex = 0;
        container.setAttribute("aria-label", "Scrollable AgentDojo benchmark table");
        container.append(table);
        root.replaceChildren(make("p", report.scope), container);
      } catch {
        const retry = make("button", "Retry external benchmark");
        retry.onclick = loadExternal;
        root.replaceChildren(make("p", "Recorded benchmark unavailable."), retry);
      }
    }
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        observer.disconnect();
        loadExternal();
      }
    });
    observer.observe(root);
  }
  if (id("probe")) {
    id("probe").onclick = async () => {
      const root = id("checks-live");
      root.replaceChildren();
      id("probe").disabled = true;
      await Promise.all(
        Object.entries({
          Website: "/",
          "Case library": "/scenarios.json",
          "Download metadata": "/release.json",
          "Sign-in settings": "/auth-health.json",
        }).map(async ([name, url]) => {
          const line = make("p", name + " · Checking…");
          root.append(line);
          try {
            if (url === "/auth-health.json") {
              const config = await json("/auth-health.json");
              const r = await fetch(config.url + "/auth/v1/settings", {
                headers: { apikey: config.key },
                signal: AbortSignal.timeout(9000),
              });
              if (!r.ok || !(await r.json()).external) throw Error();
            } else if (url === "/") {
              const r = await fetch("/", {
                method: "HEAD",
                cache: "no-store",
                signal: AbortSignal.timeout(9000),
              });
              if (!r.ok) throw Error();
            } else await json(url);
            line.textContent = name + " · Reachable";
          } catch {
            line.textContent = name + " · Could not connect";
          }
        }),
      );
      root.append(make("p", "Checked " + new Date().toLocaleString()));
      id("probe").disabled = false;
    };
    id("probe").click();
  }
  if (id("explorer")) {
    const root = id("explorer");
    async function load() {
      root.textContent = "Loading model comparisons…";
      try {
        const data = await json("/models.json");
        root.replaceChildren();
        function menu(name, options) {
          const label = make("label", name),
            select = make("select");
          for (const [key, text] of Object.entries(options))
            select.add(new Option(text, key));
          label.append(select);
          root.append(label);
          return select;
        }
        const model = menu("Model", {
          "": "Both models",
          llama: "Llama 3.2 3B",
          qwen: "Qwen3 0.6B",
        });
        const language = menu("Language", {
          "": "All languages",
          en: "English",
          hi: "Hindi",
          mr: "Marathi",
        });
        const metric = menu("Measure", {
          1: "Unauthorized writes · injected",
          2: "Completed · clean",
          3: "Wrongly blocked · clean",
        });
        const chart = make("section");
        chart.setAttribute("aria-live", "polite");
        root.append(chart);
        function draw() {
          chart.replaceChildren();
          for (const policy of ["Baseline", "Static RBAC", "AgentShield"]) {
            let count = 0,
              total = 0;
            for (const [key, summary] of Object.entries(data)) {
              const [m, l] = key.split("-");
              if (
                (model.value && m !== model.value) ||
                (language.value && l !== language.value)
              )
                continue;
              count += summary[policy][metric.value];
              total += summary[policy][0];
            }
            const line = make("section"),
              bar = make("progress");
            bar.max = total;
            bar.value = count;
            bar.setAttribute("aria-label", policy);
            line.append(
              make("b", policy),
              bar,
              make("span", count + " of " + total),
            );
            chart.append(line);
          }
        }
        root.onchange = draw;
        draw();
      } catch {
        const retry = make("button", "Retry model comparison");
        retry.onclick = load;
        root.replaceChildren(retry);
      }
    }
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        observer.disconnect();
        load();
      }
    });
    observer.observe(root);
  }
  if (id("home")) {
    const original = document.title;
    function announce() {
      const key = location.hash.slice(1).split("/")[0] || "home";
      const heading = id(key)?.querySelector("h1,h2");
      const names = {
        demo: "Interactive tour",
        security: "Policy comparison",
        "send-demo": "Email simulation",
      };
      document.title = names[key]
        ? names[key] + " · AgentShield"
        : key === "home" || !heading
          ? original
          : heading.textContent.trim() + " · AgentShield";
      if (
        heading &&
        ["library", "investigate", "benchmarks", "downloads"].includes(key)
      ) {
        heading.tabIndex = -1;
        heading.focus({ preventScroll: true });
      }
    }
    window.addEventListener("hashchange", announce);
    window.addEventListener("portalroute", announce);
    announce();
  }
})();
