// Pure policy logic, shared by the worker and tests. The installer supplies sites.
export function access(snapshot, configuredSites, now = Date.now() / 1000) {
  const valid = snapshot?.version === 1 && typeof snapshot.enabled === "boolean" &&
    Number.isFinite(snapshot.generatedAt) && snapshot.expires && snapshot.sites &&
    JSON.stringify(snapshot.sites) === JSON.stringify(configuredSites);
  const fresh = valid && now >= snapshot.generatedAt - 1 && now - snapshot.generatedAt <= 6;
  const disabled = valid && !snapshot.enabled;
  return {
    connected: Boolean(fresh || disabled),
    disabled: Boolean(disabled),
    blocked: Object.keys(configuredSites).filter(site => !disabled && !(fresh &&
      Number.isFinite(snapshot.expires[site]) && snapshot.expires[site] > now)),
  };
}

export function siteForURL(raw, sites) {
  try {
    const url = new URL(raw);
    if (!["http:", "https:"].includes(url.protocol)) return null;
    const host = url.hostname.toLowerCase().replace(/\.$/, "");
    return Object.keys(sites).find(site => sites[site].includes(host)) ?? null;
  } catch { return null; }
}

export function rulesFor(blocked, sites, page) {
  return blocked.flatMap(site => sites[site]).sort().map((host, index) => ({
    id: index + 1,
    priority: 1,
    action: {type: "redirect", redirect: {regexSubstitution: page + "#\\0"}},
    condition: {
      regexFilter: "^https?://" + host.replace(/\./g, "\\.") + "\\.?(?::[0-9]+)?/.*",
      isUrlFilterCaseSensitive: false,
      resourceTypes: ["main_frame"],
    },
  }));
}
