if (location.href === "http://127.0.0.1:18791/review") {
  chrome.runtime.sendMessage("draft").then((text) => {
    const input = document.querySelector("textarea#draft");
    if (!input || !text || input.value) return;
    if (text.length > 2000) {
      alert(
        "Select a shorter passage. AgentShield accepts up to 2,000 characters.",
      );
      return;
    }
    input.value = text;
    input.focus();
  });
}
