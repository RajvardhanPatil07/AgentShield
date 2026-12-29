const home = "http://127.0.0.1:18791/review";
chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({
    id: "review",
    title: "Review selection in AgentShield (up to 2,000 characters)",
    contexts: ["selection"],
  });
});
chrome.action.onClicked.addListener(() => chrome.tabs.create({ url: home }));
chrome.contextMenus.onClicked.addListener(async (info) => {
  if (info.menuItemId !== "review" || !info.selectionText) return;
  const tab = await chrome.tabs.create({ url: "about:blank" });
  await chrome.storage.session.set({
    [tab.id]: { text: info.selectionText, expires: Date.now() + 60000 },
  });
  await chrome.tabs.update(tab.id, { url: home });
});
chrome.tabs.onRemoved.addListener((id) =>
  chrome.storage.session.remove(String(id)),
);
chrome.runtime.onMessage.addListener((message, sender, respond) => {
  if (
    message !== "draft" ||
    sender.url !== home ||
    !sender.tab ||
    sender.frameId !== 0
  )
    return;
  const key = String(sender.tab.id);
  chrome.storage.session.get(key).then(async (data) => {
    await chrome.storage.session.remove(key);
    respond(data[key]?.expires > Date.now() ? data[key].text : null);
  });
  return true;
});
