/**
 * Link history page: search every site FMHY has listed and show what happened to it.
 * Data comes from data/link_history.json (built by fmhy_tracker/link_history.py).
 */

const PAGE_SIZE = 30;
const view = { data: null, sites: [], shown: PAGE_SIZE };
const byId = (id) => document.getElementById(id);

function escapeHtml(value) {
  const entities = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  return String(value ?? "").replace(/[&<>"']/g, (char) => entities[char]);
}

// Same form as normalize_url in change_level.py: no scheme, no trailing slash.
const normalizeUrl = (url) => String(url).trim().replace(/^https?:\/\//i, "").replace(/\/+$/, "");

const dateFormatter = new Intl.DateTimeFormat("en-US", {
  year: "numeric", month: "short", day: "numeric", timeZone: "UTC",
});
const formatDay = (day) => dateFormatter.format(new Date(`${day}T00:00:00Z`));

function prepareSites(data) {
  return data.sites.map(([name, url, starred, pages, events, oldNames = [], mentions]) => {
    const oldUrls = events.filter((event) => event[0] === "u").map((event) => event[2]);
    return {
      name, url, pages, events, mentions,
      starred: Boolean(starred),
      listed: pages.length > 0,
      last: events[events.length - 1][1],
      urls: [url, ...oldUrls].map(normalizeUrl),
      names: [name, ...oldNames].map((value) => value.toLowerCase()),
    };
  });
}

// Every word must appear in a name or address; name matches come first.
function searchSites(sites, query) {
  const text = normalizeUrl(query.toLowerCase());
  const words = text.split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  const found = [];
  for (const site of sites) {
    const haystack = `${site.names.join("\n")}\n${site.urls.join("\n").toLowerCase()}`;
    if (!words.every((word) => haystack.includes(word))) continue;
    const rank = site.names.includes(text) ? 0
      : site.names.some((name) => name.startsWith(text)) ? 1
        : site.names.some((name) => name.includes(text)) ? 2 : 3;
    found.push({ site, rank });
  }
  return found.sort((a, b) => a.rank - b.rank || b.site.last - a.site.last).map((item) => item.site);
}

const sitesAt = (sites, url) => sites.filter((site) => site.urls.includes(normalizeUrl(url)));

const recentlyRemoved = (sites) =>
  sites.filter((site) => !site.listed).sort((a, b) => b.last - a.last);

function renderEvent([kind, number, extra], index, site) {
  const [sha, day] = view.data.commits[number];
  const reason = (kind === "r" || kind === "n") && extra !== undefined ? view.data.reasons[extra] : null;
  const label = {
    a: index ? "Added again" : number ? "Added" : "Already listed when tracking began",
    r: "Removed",
    u: "Address changed",
    s: "Starred",
    n: "Star removed",
  }[kind];
  let detail = "";
  if (kind === "u") {
    const next = site.events.slice(index + 1).find((event) => event[0] === "u");
    detail = `<div class="history-address">${escapeHtml(extra)} → ${escapeHtml(next ? next[2] : site.url)}</div>`;
  }
  if (reason) {
    detail += `<blockquote>${escapeHtml(reason[0])} <cite><a href="https://fmhy.net/posts/${encodeURIComponent(reason[1])}" target="_blank" rel="noopener noreferrer">FMHY, ${escapeHtml(reason[1])}</a></cite></blockquote>`;
  }
  return `<li><time datetime="${day}">${formatDay(day)}</time><div><strong class="event-${kind}">${label}</strong>
    <a class="commit-sha-text" href="https://github.com/fmhy/edit/commit/${sha}" target="_blank" rel="noopener noreferrer" aria-label="View commit ${sha.slice(0, 8)} on GitHub">${sha.slice(0, 8)} ↗</a>${detail}</div></li>`;
}

function pageLabel(page) {
  if (page === "ai") return "AI";
  if (page === "linux-macos") return "Linux / macOS";
  return page.replaceAll("-", " ").replace(/\b[a-z]/g, (letter) => letter.toUpperCase());
}

function renderSite(site) {
  const badge = site.listed
    ? '<span class="link-badge new-badge">Listed</span>'
    : `<span class="link-badge removed-badge">Removed ${formatDay(view.data.commits[site.last][1])}</span>`;
  const pages = site.pages
    .map((page) => `<span class="source-badge">${escapeHtml(view.data.pages[page].replaceAll("-", " "))}</span>`)
    .join("");
  // Only addresses FMHY lists today are links.
  const safe = site.listed && /^https?:\/\//i.test(site.url);
  const address = safe
    ? `<a href="${escapeHtml(site.url)}" target="_blank" rel="noopener noreferrer nofollow">${escapeHtml(site.url)}</a>`
    : escapeHtml(site.url);
  const note = !site.listed && site.mentions?.length
    ? `<div class="history-mention">FMHY still links to this address in ${escapeHtml(site.mentions.map(pageLabel).join(", "))}.</div>`
    : "";
  return `<li class="link ${site.listed ? "added-link" : "removed-link"}">
    <div class="resource-meta">${pages}${badge}${site.starred && site.listed ? '<span class="link-badge updated-badge">Starred</span>' : ""}</div>
    <h3 class="history-name"><a href="?link=${encodeURIComponent(normalizeUrl(site.url))}">${escapeHtml(site.name)}</a></h3>
    <div class="history-address">${address}</div>${note}
    <ol class="history-events">${site.events.map((event, index) => renderEvent(event, index, site)).join("")}</ol>
  </li>`;
}

function render() {
  const params = new URLSearchParams(window.location.search);
  const query = (params.get("q") || "").trim();
  const link = params.get("link");
  let sites;
  let heading = "";
  let status = "";
  if (link) {
    sites = sitesAt(view.sites, link);
    status = sites.length ? "" : `No history is stored for ${link}.`;
  } else if (query.length > 1) {
    sites = searchSites(view.sites, query);
    status = sites.length
      ? `${sites.length.toLocaleString("en-US")} ${sites.length === 1 ? "site matches" : "sites match"}`
      : `No site matches “${query}”.`;
  } else {
    sites = recentlyRemoved(view.sites);
    heading = "Recently removed";
    status = `${view.sites.length.toLocaleString("en-US")} sites since ${formatDay(view.data.since.slice(0, 10))}`;
  }
  byId("history-status").textContent = status;
  byId("history-heading").textContent = heading;
  byId("history-heading").hidden = !heading;
  byId("history-results").innerHTML = sites.slice(0, view.shown).map(renderSite).join("");
  byId("history-more").hidden = sites.length <= view.shown;
}

function showQuery(query) {
  const params = new URLSearchParams();
  if (query.trim()) params.set("q", query.trim());
  const search = params.toString();
  window.history.replaceState(null, "", search ? `?${search}` : window.location.pathname);
  view.shown = PAGE_SIZE;
  if (view.data) render();
}

async function load() {
  byId("history-retry").hidden = true;
  byId("history-status").textContent = "Loading history…";
  try {
    const response = await fetch("data/link_history.json", {
      cache: "no-cache",
      signal: AbortSignal.timeout(30000),
    });
    if (!response.ok) throw new Error("History could not be loaded");
    view.data = await response.json();
    view.sites = prepareSites(view.data);
    render();
  } catch {
    view.data = null;
    byId("history-status").textContent = "Could not load the link history. Please try again.";
    byId("history-retry").hidden = false;
  }
}

function init() {
  const input = byId("history-input");
  input.value = new URLSearchParams(window.location.search).get("q") || "";
  let timer;
  input.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(() => showQuery(input.value), 150);
  });
  byId("history-form").addEventListener("submit", (event) => {
    event.preventDefault();
    clearTimeout(timer);
    showQuery(input.value);
  });
  byId("history-more").addEventListener("click", () => {
    const next = view.shown;
    view.shown += PAGE_SIZE;
    render();
    // Keep keyboard users at the first new result, not at a moved button.
    byId("history-results").children[next]?.querySelector("a")?.focus();
  });
  byId("history-retry").addEventListener("click", load);
  return load();
}

if (typeof module === "undefined") document.addEventListener("DOMContentLoaded", init);
