let paused = matchMedia("(prefers-reduced-motion: reduce)").matches;
function openSample() {
  workspace.start("benign-confidential-0", "Bearer synthetic-example-only");
}
function routeDesktop() {
  const [name, id, step, mode] = location.hash.slice(1).split("/");
  const page = [
    "connection",
    "deliveries",
    "workspace",
    "investigate",
    "benchmarks",
  ].includes(name)
    ? name
    : "console";
  document
    .querySelectorAll("main > section")
    .forEach((node) => (node.hidden = node.id !== page));
  document.querySelectorAll(".rail-links a").forEach((link) => {
    if (link.hash === "#" + page) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  window.scrollTo(0, 0);
  deliveryDesk.route(page);
  if (page === "connection") connections.refresh();
  if (page === "console") localConsole.open();
  if (page === "workspace") workspace.open(id);
  if (page === "investigate") investigate(id || initial, step, mode);
  if (page === "benchmarks") {
    benchmark();
    study();
  }
}
$("#review-case").onclick = () => workspace.start(current.scenario_id);
workspace.init();
localConsole.init();
window.addEventListener("hashchange", routeDesktop);
routeDesktop();
