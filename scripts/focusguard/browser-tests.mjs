import assert from "node:assert/strict";
import {mkdtemp, cp, writeFile, rm} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {pathToFileURL} from "node:url";

const directory = await mkdtemp(join(tmpdir(), "focusguard-browser-"));
const realNow = Date.now;
const realInterval = globalThis.setInterval;
const realTimeout = globalThis.setTimeout;
try {
  await cp(new URL("./chrome/", import.meta.url), directory, {recursive: true});
  await writeFile(join(directory, "package.json"), '{"type":"module"}');
  const sites = {x: ["x.com", "www.x.com"], youtube: ["youtube.com"]};
  await writeFile(join(directory, "config.js"), `export const sites = ${JSON.stringify(sites)};`);
  const {access, siteForURL, rulesFor} = await import(pathToFileURL(join(directory, "policy.js")));
  const state = (now, expires = {}) => ({version: 1, enabled: true, generatedAt: now, sites, expires});
  assert.deepEqual(access(state(100, {x: 105}), sites, 104).blocked, ["youtube"]);
  assert.deepEqual(access(state(100, {x: 105}), sites, 105).blocked, ["x", "youtube"]);
  assert.deepEqual(access(state(100, {x: 999}), sites, 107).blocked, ["x", "youtube"]);
  assert.deepEqual(access(state(100, {x: 999}), sites, 98).blocked, ["x", "youtube"]);
  assert.deepEqual(access(null, sites, 100).blocked, ["x", "youtube"]);
  assert.deepEqual(access({...state(100), sites: {other: ["other.com"]}}, sites, 100).blocked, ["x", "youtube"]);
  assert.deepEqual(access({...state(100), enabled: false}, sites, 10000).blocked, []);
  assert.equal(siteForURL("https://X.COM.:443/home", sites), "x");
  for (const url of ["https://x.com.evil.test", "https://evil.test/x.com", "https://x.com@evil.test", "file:///x.com", "bad"]) {
    assert.equal(siteForURL(url, sites), null);
  }
  const rules = rulesFor(["x"], sites, "chrome-extension://test/blocked.html");
  const xRule = rules.find(rule => new RegExp(rule.condition.regexFilter, "i").test("https://x.com/home"));
  assert.ok(xRule);
  assert.equal(xRule.action.redirect.regexSubstitution, "chrome-extension://test/blocked.html#\\0");
  assert.equal(new RegExp(xRule.condition.regexFilter, "i").test("https://x.com.evil.test/"), false);

  // Exercise the real service worker against simulated Chrome events and clocks.
  const event = () => ({listeners: [], addListener(fn) { this.listeners.push(fn); },
    emit(...args) { for (const fn of this.listeners) fn(...args); }});
  let now = 100;
  Date.now = () => now * 1000;
  const intervals = [];
  globalThis.setInterval = fn => { intervals.push(fn); return intervals.length; };
  globalThis.setTimeout = () => 1;
  let dynamicRules = [];
  let tabs = [];
  let native;
  globalThis.chrome = {
    runtime: {getURL: path => `chrome-extension://test/${path}`, lastError: null,
      connectNative() { native = {onMessage: event(), onDisconnect: event()}; return native; },
      onStartup: event(), onInstalled: event(), onMessage: event()},
    tabs: {onUpdated: event(), onActivated: event(),
      async query() { return tabs.map(tab => ({...tab})); },
      async get(id) { return {...tabs.find(tab => tab.id === id)}; },
      async update(id, update) { Object.assign(tabs.find(tab => tab.id === id), update); }},
    declarativeNetRequest: {
      async getDynamicRules() { return dynamicRules; },
      async updateDynamicRules({addRules}) { dynamicRules = addRules; }},
    action: {async setBadgeText() {}, async setTitle() {}},
    alarms: {onAlarm: event(), create() {}},
  };
  const settle = async () => { for (let n = 0; n < 12; n++) await new Promise(setImmediate); };
  await import(pathToFileURL(join(directory, "background.js")));
  await settle();
  assert.equal(dynamicRules.length, 3, "startup blocks until connected");
  native.onMessage.emit(state(now, {x: 105}));
  await settle();
  assert.equal(dynamicRules.length, 1, "unlock only removes that site's rules");
  tabs = [{id: 1, url: "https://x.com/home"}, {id: 2, url: "https://work.test/"},
          {id: 3, url: "https://www.x.com/messages"}];
  now = 105;
  intervals[0]();
  await settle();
  assert.ok(tabs[0].url.startsWith("chrome-extension://test/blocked.html#https://x.com/home"));
  assert.equal(tabs[1].url, "https://work.test/", "unrelated tabs untouched");
  assert.ok(tabs[2].url.startsWith("chrome-extension:"), "all matching tabs redirected");
  tabs[0].url = "https://x.com/home";
  chrome.tabs.onUpdated.emit(1, {}, {...tabs[0]});
  await settle();
  assert.ok(tabs[0].url.startsWith("chrome-extension:"), "Back/reopen re-blocked");
  native.onMessage.emit(state(now, {x: 110}));
  await settle();
  tabs[0].url = "https://x.com/home";
  chrome.tabs.onUpdated.emit(1, {}, {...tabs[0]});
  await settle();
  assert.equal(tabs[0].url, "https://x.com/home", "fresh unlock permits browsing");
  native.onMessage.emit(state(now));
  await settle();
  assert.ok(tabs[0].url.startsWith("chrome-extension:"), "manual lock redirects immediately");
  native.onMessage.emit(state(now, {x: 1000}));
  await settle();
  tabs[0].url = "https://x.com/home";
  now = 112;
  intervals[0]();
  await settle();
  assert.ok(tabs[0].url.startsWith("chrome-extension:"), "stopped daemon heartbeat fails closed");
  native.onMessage.emit(state(now, {x: 1000}));
  await settle();
  tabs[0].url = "https://x.com/home";
  native.onDisconnect.emit();
  await settle();
  assert.ok(tabs[0].url.startsWith("chrome-extension:"), "host disconnect fails closed");
  chrome.alarms.onAlarm.emit();
  native.onMessage.emit(state(now, {x: 115}));
  await settle();
  tabs[0].url = "https://x.com/home";
  now = 500;
  intervals[0]();
  await settle();
  assert.ok(tabs[0].url.startsWith("chrome-extension:"), "wake after expiry blocks");
  native.onMessage.emit(state(now, {x: 1000}));
  await settle();
  assert.equal(dynamicRules.length, 1);
  tabs[0].url = "https://x.com/home";
  await import(pathToFileURL(join(directory, "background.js")).href + "?restart=1");
  await settle();
  assert.equal(dynamicRules.length, 3, "worker restart does not trust a previous unlock");
  assert.ok(tabs[0].url.startsWith("chrome-extension:"), "restored tabs checked on startup");
  native.onMessage.emit(state(now, {x: 1000}));
  await settle();
  assert.equal(dynamicRules.length, 1, "fresh daemon state restores a still-valid break");
  native.onMessage.emit(state(now, {x: 505, youtube: 505}));
  await settle();
  assert.equal(dynamicRules.length, 0, "shared window opens both selected sites");
  tabs = [{id: 1, url: "https://x.com/home"}, {id: 2, url: "https://youtube.com/"},
          {id: 3, url: "https://work.test/"}];
  now = 505;
  intervals.at(-1)(); // The current worker's timer after the simulated restart.
  await settle();
  assert.ok(tabs[0].url.startsWith("chrome-extension:"), "first site closes at shared deadline");
  assert.ok(tabs[1].url.startsWith("chrome-extension:"), "second site closes at shared deadline");
  assert.equal(tabs[2].url, "https://work.test/", "shared expiry leaves unrelated tab untouched");
  native.onMessage.emit({...state(now), enabled: false});
  await settle();
  assert.equal(dynamicRules.length, 0, "uninstall removes browser rules");
  console.log("PASS: browser policy, expiry, tabs, reconnect, sleep/wake, and uninstall tests");
} finally {
  Date.now = realNow;
  globalThis.setInterval = realInterval;
  globalThis.setTimeout = realTimeout;
  delete globalThis.chrome;
  await rm(directory, {recursive: true, force: true});
}
