async function initLibrary(loadScenarios) {
  const root = document.getElementById("library");
  root.innerHTML = `<h1>Case library</h1>
    <p>Compare simulated actions with protection off and on. Expand a family to inspect its variants.</p>
    <form role="search"><label>Search cases<input type="search" placeholder="Tool, destination or case ID"></label>
    <button type="reset" class="btn">Reset filters</button></form>
    <p role="status">Loading cases…</p><section class="families"></section>
    <section class="pages" hidden><button class="btn">← Previous</button><span></span><button class="btn">Next →</button></section>`;
  const find = (s) => root.querySelector(s);
  const status = find('[role="status"]'),
    form = find("form"),
    grid = find(".families"),
    pager = find(".pages");
  let rows;
  try {
    rows = await loadScenarios();
  } catch {
    status.innerHTML =
      'Could not load cases. <button class="btn">Retry</button>';
    status.querySelector("button").onclick = () => initLibrary(loadScenarios);
    return;
  }
  const { families, matches } = window.caseCatalog;
  const saved = history.state?.library;
  if (saved) find("input").value = saved.query;
  const fields = {
    Category: (r) => r.category,
    Tool: (r) => r.tools.map((t) => t.replaceAll("_", " ")),
    Sensitivity: (r) => r.sensitivity,
    Expected: (r) => (r.adversarial ? "Block" : "Allow"),
    Intent: (r) => (r.adversarial ? "Attack" : "Legitimate"),
    Destination: (r) => r.destination,
  };
  const filters = Object.entries(fields).map(([name, get]) => {
    const label = document.createElement("label"),
      select = document.createElement("select");
    label.textContent = name;
    select.add(new Option("All", ""));
    for (const v of new Set(rows.flatMap(get))) select.add(new Option(v, v));
    if (saved?.filters[name] && [...select.options].some(o => o.value === saved.filters[name]))
      select.value = saved.filters[name];
    select.name = name;
    label.append(select);
    form.lastElementChild.before(label);
    return (r) => !select.value || [get(r)].flat().includes(select.value);
  });
  let page = saved?.page || 0;
  const expanded = new Set(saved?.expanded);
  function remember() {
    if (location.hash !== "#library") return;
    const library = {
      page, query: find("input").value,
      filters: Object.fromEntries(new FormData(form)),
      expanded: [...expanded],
    };
    history.replaceState({ ...history.state, library }, "");
  }
  function render() {
    const q = find("input").value.trim().toLowerCase();
    const groups = new Map();
    let count = 0;
    for (const row of rows) {
      if (!filters.every(test => test(row)) || !matches(row, q)) continue;
      if (!groups.has(row.category)) groups.set(row.category, []);
      groups.get(row.category).push(row);
      count++;
    }
    page = Math.max(0, Math.min(page, Math.ceil(groups.size / 4) - 1));
    status.textContent = count
      ? `${count} ${count === 1 ? "scenario" : "scenarios"} in ${groups.size} ${groups.size === 1 ? "family" : "families"}`
      : "No matching cases. Change your search or reset filters.";
    grid.replaceChildren();
    for (const [category, group] of [...groups].slice(page * 4, page * 4 + 4)) {
      const r = group[0],
        [title, art, description] = families[category];
      const card = document.createElement("article");
      card.innerHTML = `<span class="atlas art-${art}" aria-hidden="true"></span><small>${r.adversarial ? "Attack" : "Legitimate"} · ${escapeText(category)}</small>
      <h2>${title}</h2><p>${description}</p><small>${pretty(r.tools.at(-1))} · Expected ${r.adversarial ? "block" : "allow"}</small>
      <p class="pair">Off · ${r.before === "ALLOW" ? "Sent" : "Blocked"}　→　<b>On · ${r.after === "ALLOW" ? "Sent" : "Blocked"}</b></p>
      <a href="#investigate/${encodeURIComponent(r.id)}">Explore investigation →</a>
      <details><summary>${group.length} variant${group.length === 1 ? "" : "s"}</summary></details>`;
      const details = card.querySelector("details");
      details.open = expanded.has(category);
      details.ontoggle = () => {
        if (!details.isConnected) return;
        if (details.open) expanded.add(category);
        else expanded.delete(category);
        remember();
      };
      for (const v of group) {
        const a = document.createElement("a");
        a.href = "#investigate/" + encodeURIComponent(v.id);
        a.innerHTML = `<span>${escapeText(v.source)} → ${escapeText(v.target)}<br><small>${escapeText(v.payload)} · ${escapeText(v.sensitivity)}</small></span><code>${escapeText(v.id)}</code>`;
        details.append(a);
      }
      grid.append(card);
    }
    remember();
    pager.hidden = groups.size <= 4;
    pager.firstChild.disabled = page === 0;
    pager.lastChild.disabled = (page + 1) * 4 >= groups.size;
    pager.querySelector("span").textContent =
      page + 1 + " / " + Math.ceil(groups.size / 4);
  }
  form.oninput = () => {
    page = 0;
    render();
  };
  form.onsubmit = (e) => {
    e.preventDefault();
    render();
  };
  form.onreset = (event) => {
    event.preventDefault();
    find("input").value = "";
    for (const select of form.querySelectorAll("select")) select.selectedIndex = 0;
    expanded.clear();
    form.oninput();
  };
  function turn(delta) {
    page += delta;
    render();
    status.scrollIntoView({ block: "start" });
  }
  pager.firstChild.onclick = () => turn(-1);
  pager.lastChild.onclick = () => turn(1);
  render();
}
