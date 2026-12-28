const original = location.hash.slice(1);
const button = document.getElementById("return");
async function update() {
  try {
    const status = await chrome.runtime.sendMessage({type: "status"});
    let site;
    try {
      const url = new URL(original);
      if (["https:", "http:"].includes(url.protocol)) {
        site = Object.keys(status.sites).find(key => status.sites[key].includes(
          url.hostname.toLowerCase().replace(/\.$/, "")));
      }
    } catch { /* Directly opened blocked page has no return destination. */ }
    const allowed = site && !status.blocked.includes(site);
    document.getElementById("heading").textContent = allowed ? "Ready when you are." : "Time’s up.";
    document.getElementById("message").textContent = allowed
      ? "Your page is saved below."
      : "This site is blocked. Your next task is waiting.";
    document.getElementById("connection").textContent = !status.connected
      ? "Waiting for FocusGuard. If this persists, run focusguard install and reload the extension."
      : status.disabled ? "FocusGuard has been uninstalled."
      : allowed ? "Your break is active. You can return to your page." : "FocusGuard is connected.";
    button.hidden = !allowed;
  } catch {
    button.hidden = true;
    document.getElementById("connection").textContent = "Reload this page to reconnect to FocusGuard.";
  }
}
button.addEventListener("click", () => { location.replace(original); });
setInterval(update, 1000);
update();
