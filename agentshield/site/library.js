async function initLibrary(loadScenarios) {
  const root = document.getElementById("library");
  if (!root || root.dataset.ready) return;
  root.dataset.ready = "true";
  root.innerHTML = `
    <div class="library-inner">
      <h2>Explore the <em>case files.</em></h2>
      <p>Search 68 simulated workflows and compare each decision with protection on and off.</p>
      <form role="search">
        <input type="search" aria-label="Search cases" placeholder="Search scenarios, tools or case IDs" />
        <button type="submit" aria-label="Show search results">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20V4m-7 7 7-7 7 7"/></svg>
        </button>
      </form>
      <div class="library-suggestions">
        <button>Confidential</button><button>Webhook</button><button>Partner</button><button>Inbox</button>
      </div>
      <div class="library-filters" role="group" aria-label="Filter cases">
        <button aria-pressed="true">All cases</button><button aria-pressed="false">Attacks</button><button aria-pressed="false">Legitimate</button>
        <span role="status">Loading…</span>
      </div>
      <div class="library-grid"></div>
      <div class="library-pager" hidden><button>← Previous</button><span></span><button>Next →</button></div>
    </div>`;

  const query = (selector) => root.querySelector(selector);
  const grid = query(".library-grid");
  const input = query("input");
  const status = query('[role="status"]');
  const filters = [...root.querySelectorAll(".library-filters button")];
  const pager = query(".library-pager");
  const pageSize = 6;
  let page = 0;
  let filter = 0;
  let cases;

  const illustrations = {
    "untrusted destination": "mail",
    "confidential context": "file",
    "tool/destination mismatch": "globe",
    "argument ambiguity": "lock",
    "public internal email": "plane",
    "authorized external email": "shield",
    "authorized webhook": "globe",
    "authorized confidential email": "lock",
  };

  function card(item) {
    const link = document.createElement("a");
    link.href = "#investigate/" + encodeURIComponent(item.id);
    const art = illustrations[item.category] || "mail";
    link.innerHTML = `<div class="illustration cover-${art}" aria-hidden="true"><div class="atlas art-${art}"></div></div><div class="library-card-top">
      <span>${item.adversarial ? "Attack" : "Legitimate"}</span>
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 19 19 5M6 5h13v13"/></svg>
      </div><strong></strong><p></p><code></code>`;
    link.querySelector("strong").textContent = item.category;
    link.querySelector("p").textContent = item.task;
    link.querySelector("code").textContent = item.id;
    return link;
  }

  function render() {
    if (!cases) return;
    const term = input.value.toLowerCase().trim();
    const matches = cases.filter(
      (item) =>
        (!filter || item.adversarial === (filter === 1)) &&
        [item.id, item.category, item.task, ...item.tools].some(
          (field) =>
            field.toLowerCase().includes(term) ||
            field.replaceAll("_", " ").includes(term),
        ),
    );
    const count = matches.length;
    status.textContent = count + (count === 1 ? " case" : " cases");
    grid.replaceChildren(
      ...matches.slice(page * pageSize, (page + 1) * pageSize).map(card),
    );
    if (!count) {
      grid.innerHTML =
        "<div>No matching cases. <button>Reset search</button></div>";
      grid.querySelector("button").onclick = () => {
        input.value = "";
        filters[0].click();
        input.focus();
      };
    }
    pager.hidden = count <= pageSize;
    pager.firstElementChild.disabled = page === 0;
    pager.lastElementChild.disabled = (page + 1) * pageSize >= count;
    pager.querySelector("span").textContent =
      `${page + 1} / ${Math.ceil(count / pageSize)}`;
  }

  const changePage = (next) => {
    page = next;
    render();
    query(".library-filters").scrollIntoView({ block: "start" });
  };
  pager.firstElementChild.onclick = () => changePage(page - 1);
  pager.lastElementChild.onclick = () => changePage(page + 1);
  input.oninput = () => {
    page = 0;
    render();
  };
  query("form").onsubmit = (event) => {
    event.preventDefault();
    changePage(0);
  };
  filters.forEach(
    (button, index) =>
      (button.onclick = () => {
        filter = index;
        filters.forEach((tab, i) =>
          tab.setAttribute("aria-pressed", String(index === i)),
        );
        page = 0;
        render();
      }),
  );
  root.querySelectorAll(".library-suggestions button").forEach(
    (button) =>
      (button.onclick = () => {
        input.value = button.textContent;
        filters[0].click();
      }),
  );

  try {
    const categories = new Map();
    const rows = await loadScenarios();
    // Alternate categories so the first page covers distinct workflows.
    for (const item of rows) {
      if (!categories.has(item.category)) categories.set(item.category, []);
      categories.get(item.category).push(item);
    }
    cases = [];
    while (cases.length < rows.length) {
      for (const group of categories.values())
        if (group.length) cases.push(group.shift());
    }
    render();
  } catch {
    status.textContent = "Unavailable";
    grid.innerHTML =
      "<div>Couldn’t load the case library. <button>Retry</button></div>";
    grid.querySelector("button").onclick = () => {
      delete root.dataset.ready;
      initLibrary(loadScenarios);
    };
  }
}
