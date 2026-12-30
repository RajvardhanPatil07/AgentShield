// Older installers open the root URL for pairing. Preserve the callback verbatim.
const params = new URLSearchParams(location.search);
if (params.has("origin") || params.has("code") || params.has("error") ||
    /^#(access_token|error)=/.test(location.hash)) {
  location.replace("/account" + location.search + location.hash);
}

// Set this before layout so a reload cannot restore a partially watched tour.
if (["", "#home"].includes(location.hash) &&
    performance.getEntriesByType("navigation")[0]?.type !== "back_forward") {
  history.scrollRestoration = "manual";
  window.addEventListener("pageshow", () => {
    requestAnimationFrame(() => {
      if (["", "#home"].includes(location.hash)) {
        window.scrollTo({top: 0, behavior: "instant"});
      }
      history.scrollRestoration = "auto";
    });
  }, {once: true});
}
