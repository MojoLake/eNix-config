// Covers back/forward cache and site service workers, which can bypass network
// redirects. Runs in Chrome's isolated world, independently of page scripts.
let busy = false;
async function check() {
  if (busy) return;
  busy = true;
  try {
    const status = await chrome.runtime.sendMessage({type: "status"});
    const host = location.hostname.toLowerCase().replace(/\.$/, "");
    const site = Object.keys(status.sites).find(key => status.sites[key].includes(host));
    if (site && status.blocked.includes(site)) {
      location.replace(chrome.runtime.getURL("blocked.html") + "#" + location.href);
    }
  } catch { /* The worker's tab sweep also covers existing pages after reload. */ }
  finally { busy = false; }
}
addEventListener("pageshow", check);
addEventListener("focus", check);
document.addEventListener("visibilitychange", check);
setInterval(check, 1000);
check();
