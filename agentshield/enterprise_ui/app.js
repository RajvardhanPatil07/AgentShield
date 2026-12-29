const $ = selector => document.querySelector(selector);
function escapeText(value) {
  const node = document.createElement("span");
  node.textContent = String(value);
  return node.innerHTML;
}
const pretty = value => escapeText(String(value).replaceAll("_", " "));
async function get(url) {
  const response = await fetch(url, {redirect:"error"});
  if (!response.ok) throw Error("Unavailable");
  return response.json();
}
function save(data, name) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([JSON.stringify(data)], {type:"application/json"}));
  link.download = name + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
window.addEventListener("DOMContentLoaded", () => deliveryDesk.route("deliveries"));
