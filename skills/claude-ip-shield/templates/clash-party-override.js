/**
 * Clash Party JavaScript Override for claude-ip-shield (recommended primary override).
 *
 * Replace CLAUDE_GROUP and every placeholder in CLAUDE_PROXIES with static proxy
 * node names defined under config.proxies before binding this override to your
 * active Clash Party profile. (mihomo resolves proxy-group `proxies:` entries
 * exclusively against static config.proxies; provider-backed groups require `use:`
 * explicitly.)
 *
 * Explicit lockdown mode: set CLAUDE_PROXIES = [] to emit ["REJECT"] only (all
 * Claude egress blocked). Leaving any <YOUR_...> placeholder unreplaced throws an
 * Error immediately so misconfigured profiles fail loud instead of silently loading.
 *
 * Fail-closed invariant: DIRECT is always stripped, REJECT is always appended last,
 * and empty-fallback is set to REJECT for mihomo builds that support it.
 */

const CLAUDE_GROUP = "<YOUR_CLAUDE_FAIL_CLOSED_GROUP>";
const CLAUDE_PORT = 17896;
const CLAUDE_PROXIES = [
  "<YOUR_CLEAN_RESIDENTIAL_NODE_1>",
  "<YOUR_CLEAN_RESIDENTIAL_NODE_2>",
];

const PLACEHOLDER_RE = /<YOUR_[^>]+>/;

function assertNoPlaceholder(value, label) {
  if (typeof value !== "string" || !value.trim() || PLACEHOLDER_RE.test(value)) {
    throw new Error(
      `claude-ip-shield: unreplaced placeholder in ${label}; configure your actual proxy group/node names before enabling this override`
    );
  }
}

function buildFailClosedProxies(candidates, availableProxyNames = null) {
  if (!Array.isArray(candidates)) {
    throw new Error("claude-ip-shield: CLAUDE_PROXIES must be an array (use [] for explicit lockdown mode)");
  }

  const seen = new Set();
  const list = [];
  for (const name of candidates) {
    if (name === "DIRECT" || name === "REJECT") {
      continue;
    }
    assertNoPlaceholder(name, "CLAUDE_PROXIES");
    if (availableProxyNames && !availableProxyNames.has(name)) {
      throw new Error(
        `claude-ip-shield: proxy '${name}' in CLAUDE_PROXIES was not found in config.proxies`
      );
    }
    if (!seen.has(name)) {
      seen.add(name);
      list.push(name);
    }
  }
  list.push("REJECT");
  return list;
}

function buildTopRules(groupName) {
  return [
    "AND,((PROCESS-NAME,Claude),(NETWORK,UDP),(DST-PORT,443)),REJECT",
    `PROCESS-NAME,Claude,${groupName}`,
    `PROCESS-NAME,Claude Helper,${groupName}`,
    `PROCESS-NAME,claude,${groupName}`,
    `PROCESS-NAME,claude.exe,${groupName}`,
    `PROCESS-PATH-REGEX,.*/Claude/claude-code/.*,${groupName}`,
    `DOMAIN-SUFFIX,anthropic.com,${groupName}`,
    `DOMAIN-SUFFIX,claude.ai,${groupName}`,
    `DOMAIN-SUFFIX,claude.com,${groupName}`,
    `DOMAIN-SUFFIX,claudeusercontent.com,${groupName}`,
    `DOMAIN-SUFFIX,claudemcpclient.com,${groupName}`,
    `DOMAIN-SUFFIX,claudemcpcontent.com,${groupName}`,
    `DST-PORT,3478,${groupName}`,
    `DST-PORT,19302,${groupName}`,
  ];
}

function main(config, opts = {}) {
  const groupName = opts.group !== undefined ? opts.group : CLAUDE_GROUP;
  const proxyCandidates = opts.proxies !== undefined ? opts.proxies : CLAUDE_PROXIES;
  const port = opts.port !== undefined ? opts.port : CLAUDE_PORT;

  assertNoPlaceholder(groupName, "CLAUDE_GROUP");

  const next = config && typeof config === "object" ? { ...config } : {};

  let availableProxyNames = null;
  const hasProxies = Array.isArray(next.proxies) && next.proxies.length > 0;

  if (hasProxies) {
    availableProxyNames = new Set(
      next.proxies
        .filter((p) => p && typeof p.name === "string" && p.name.length > 0)
        .map((p) => p.name)
    );
  } else if (Array.isArray(proxyCandidates) && proxyCandidates.length > 0) {
    throw new Error(
      "claude-ip-shield: cannot validate CLAUDE_PROXIES because static config.proxies is missing or empty (mihomo resolves proxies: only against config.proxies; use CLAUDE_PROXIES = [] for explicit lockdown mode)"
    );
  }

  const resolvedProxies = buildFailClosedProxies(proxyCandidates, availableProxyNames);

  // 1. Inject or replace the dedicated loopback listener pinned to groupName.
  const existingListeners = Array.isArray(next.listeners) ? next.listeners : [];
  const filteredListeners = existingListeners.filter(
    (item) => item && item.name !== "claude-only" && item.port !== port
  );
  next.listeners = [
    ...filteredListeners,
    {
      name: "claude-only",
      type: "mixed",
      port,
      listen: "127.0.0.1",
      udp: false,
      proxy: groupName,
    },
  ];

  // 2. Inject or update the fail-closed fallback proxy group ending with REJECT.
  const existingGroups = Array.isArray(next["proxy-groups"]) ? next["proxy-groups"] : [];
  const filteredGroups = existingGroups.filter((g) => g && g.name !== groupName);
  next["proxy-groups"] = [
    {
      name: groupName,
      type: "fallback",
      url: "https://api.anthropic.com/v1/models",
      interval: 120,
      "empty-fallback": "REJECT",
      proxies: resolvedProxies,
    },
    ...filteredGroups,
  ];

  // 3. Prepend top rules idempotently without duplicating existing entries.
  const topRules = buildTopRules(groupName);
  const topSet = new Set(topRules);
  const existingRules = Array.isArray(next.rules) ? next.rules : [];
  next.rules = [
    ...topRules,
    ...existingRules.filter((rule) => !topSet.has(rule)),
  ];

  return next;
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { main, buildFailClosedProxies, buildTopRules, CLAUDE_GROUP, CLAUDE_PORT };
}
