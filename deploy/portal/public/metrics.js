(() => {
  const preference = "portal-diagnostics";
  let enabled = false;
  try {
    enabled = localStorage.getItem(preference) === "yes";
  } catch {}
  const reported = new Set();
  function record(event) {
    if (!enabled || reported.has(event)) return;
    reported.add(event);
    fetch("/metrics", {
      method: "POST",
      body: event,
      credentials: "omit",
      referrerPolicy: "no-referrer",
      keepalive: true,
    }).catch(() => {});
  }
  window.addEventListener("error", () => record("error"));
  window.addEventListener("unhandledrejection", () => record("unhandled"));
  window.addEventListener("load", () => {
    record("page");
    if (performance.now() > 4000) record("slow-load");
    const toggle = document.getElementById("diagnostics");
    if (!toggle) return;
    toggle.checked = enabled;
    toggle.onchange = () => {
      enabled = toggle.checked;
      try {
        localStorage.setItem(preference, enabled ? "yes" : "no");
      } catch {
        enabled = toggle.checked = false;
      }
    };
  });
  document.addEventListener("click", (e) => {
    if (e.target.closest("a[download]")) record("download");
  });
  document.addEventListener("portal-sync-error", () => record("sync-error"));
  document.addEventListener("portal-pair", () => record("pair"));
})();
