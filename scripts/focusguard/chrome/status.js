async function update() {
  const connection = document.getElementById("connection");
  try {
    const status = await chrome.runtime.sendMessage({type: "status"});
    connection.textContent = !status.connected ? "Disconnected — sites stay blocked. Run focusguard install if needed."
      : status.disabled ? "FocusGuard is uninstalled." : "Connected to FocusGuard.";
    document.getElementById("sites").replaceChildren(...Object.keys(status.sites).map(site => {
      const item = document.createElement("li");
      const seconds = Math.max(0, Math.ceil((status.expires[site] || 0) - Date.now() / 1000));
      item.textContent = site + ": " + (status.disabled ? "blocking off" : status.blocked.includes(site)
        ? "blocked" : `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")} remaining`);
      return item;
    }));
  } catch { connection.textContent = "Reload the extension to reconnect."; }
}
setInterval(update, 1000);
update();
