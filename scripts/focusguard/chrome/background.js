import {sites} from "./config.js";
import {access, siteForURL, rulesFor} from "./policy.js";

let snapshot = null;
let port = null;
let ruleSignature = null;
let work = Promise.resolve();
const blockedPage = chrome.runtime.getURL("blocked.html");
const patterns = Object.values(sites).flat().flatMap(host =>
  [`*://${host}/*`, `*://${host}./*`]);

function current() { return access(snapshot, sites); }

async function guardTab(tab) {
  const url = tab.pendingUrl || tab.url;
  const site = siteForURL(url, sites);
  if (!site || !current().blocked.includes(site)) return;
  try {
    // Re-read after asynchronous work so an unrelated navigation isn't replaced.
    const latest = await chrome.tabs.get(tab.id);
    if ((latest.pendingUrl || latest.url) !== url || !current().blocked.includes(site)) return;
    await chrome.tabs.update(tab.id, {url: blockedPage + "#" + url});
  } catch { /* The tab may have closed while being checked. */ }
}

async function enforce() {
  const status = current();
  const signature = JSON.stringify(status.blocked);
  if (signature !== ruleSignature) {
    const previous = await chrome.declarativeNetRequest.getDynamicRules();
    await chrome.declarativeNetRequest.updateDynamicRules({
      removeRuleIds: previous.map(rule => rule.id),
      addRules: rulesFor(status.blocked, sites, blockedPage),
    });
    ruleSignature = signature;
  }
  const tabs = await chrome.tabs.query({url: patterns});
  await Promise.all(tabs.map(guardTab));
  await chrome.action.setBadgeText({text: status.connected ? "" : "!"});
  await chrome.action.setTitle({title: status.connected ? "FocusGuard connected" :
    "FocusGuard disconnected — sites remain blocked"});
}

function refresh() {
  // Serialize rule changes: an older unlock must never overwrite a newer expiry.
  work = work.then(enforce).catch(error => console.error("FocusGuard:", error));
  return work;
}

function connect() {
  if (port) return;
  try {
    const connection = chrome.runtime.connectNative("local.focusguard.browser");
    port = connection;
    connection.onMessage.addListener(message => { snapshot = message; refresh(); });
    connection.onDisconnect.addListener(() => {
      // Reading lastError acknowledges Chrome's native-host error.
      if (chrome.runtime.lastError) console.warn(chrome.runtime.lastError.message);
      port = null;
      snapshot = null;
      refresh();
      setTimeout(connect, 5000);
    });
  } catch (error) {
    port = null;
    snapshot = null;
    console.warn("FocusGuard bridge:", error);
  }
}

chrome.tabs.onUpdated.addListener((_id, _change, tab) => { guardTab(tab); });
chrome.tabs.onActivated.addListener(({tabId}) => {
  chrome.tabs.get(tabId).then(guardTab).catch(() => {});
});
chrome.runtime.onMessage.addListener((message, sender, respond) => {
  if (message?.type !== "status") return;
  const status = current();
  respond({...status, sites, expires: status.connected ? snapshot.expires : {}});
  if (sender.tab) guardTab(sender.tab);
});
chrome.runtime.onStartup.addListener(() => { connect(); refresh(); });
chrome.runtime.onInstalled.addListener(() => { connect(); refresh(); });
chrome.alarms.onAlarm.addListener(() => { connect(); refresh(); });
chrome.alarms.create("focusguard-check", {periodInMinutes: 0.5});
// The native port keeps the worker alive. Alarms recover if it is restarted.
setInterval(refresh, 1000);
connect();
refresh();
