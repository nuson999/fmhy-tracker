const { test } = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
function app(data) {
  const elements = new Map();
  function element(id) {
    if (!elements.has(id)) {
      const classes = new Set();
      elements.set(id, {
        innerHTML: "",
        textContent: "",
        value: "",
        hidden: false,
        style: {},
        dataset: {},
        classList: {
          add: (x) => classes.add(x),
          remove: (x) => classes.delete(x),
          contains: (x) => classes.has(x),
          toggle: (x, v) => (v ? classes.add(x) : classes.delete(x)),
        },
        setAttribute() {},
        focus() {},
        scrollIntoView() {},
        checked: false,
      });
    }
    return elements.get(id);
  }
  const context = vm.createContext({
    console,
    URL,
    URLSearchParams,
    AbortSignal,
    setTimeout,
    clearTimeout,
    localStorage: { getItem: () => null, setItem() {} },
    window: {
      fmhyData: data,
      location: { href: "http://localhost/", pathname: "/", search: "" },
      history: { replaceState() {} },
      matchMedia: () => ({ matches: false }),
    },
    document: {
      getElementById: element,
      querySelector: () => null,
      querySelectorAll: () => [],
      activeElement: null,
      createTreeWalker: () => ({ nextNode: () => null }),
    },
    NodeFilter: { SHOW_TEXT: 4 },
    fetch: async () => {
      throw new Error("offline");
    },
  });
  vm.runInContext(
    fs.readFileSync(path.join(__dirname, "../static/app.js"), "utf8"),
    context,
  );
  return { run: (code) => vm.runInContext(code, context), element, context };
}
const link = (name, type = "new", source = "video") => ({
  link: `* [${name}](https://example.com/${name})`,
  type,
  source,
});
const commit = (sha, added = [], removed = []) => ({
  sha,
  date: "2026-09-29T00:00:00Z",
  message: "resource changes",
  added,
  removed,
});

test("pagination excludes non-matching commits and caps one large commit at 50 rows", () => {
  const a = app({
    commits: [
      commit(
        "a",
        Array.from({ length: 65 }, (_, i) => link(`item${i}`)),
      ),
      ...Array.from({ length: 60 }, (_, i) =>
        commit(`b${i}`, [link("updated", "updated")]),
      ),
    ],
  });
  a.run('state.currentFilter = "new"; renderCommits()');
  assert.equal(
    (a.element("commits-container").innerHTML.match(/<li /g) || []).length,
    50,
  );
  assert.match(a.element("commits-container").innerHTML, /Page 1 of 2/);
  a.run("changePage(1)");
  assert.equal(
    (a.element("commits-container").innerHTML.match(/<li /g) || []).length,
    15,
  );
  assert.match(a.element("commits-container").innerHTML, /Page 2 of 2/);
});

test("facet totals include monthly data, deduplicate SHA and rows, and respect other filters", () => {
  const first = commit("a", [
    link("⭐ alpha"),
    link("⭐ alpha"),
    link("beta", "updated", "audio"),
  ]);
  const a = app({ commits: [first] });
  a.context.month = { commits: [first, commit("b", [], [link("⭐ old")])] };
  a.run(
    'state.monthlyData = month; state.showMonthly = true; state.showOnlyStarred = true; state.categoryFilter = "video"; renderCommits()',
  );
  assert.equal(a.element("total-all").textContent, 2);
  assert.equal(a.element("total-new").textContent, 1);
  assert.equal(a.element("total-removed").textContent, 1);
  a.run('state.currentFilter = "removed"; renderCommits()');
  assert.equal(a.element("total-all").textContent, 2);
  assert.equal(
    (a.element("commits-container").innerHTML.match(/<li /g) || []).length,
    1,
  );
  assert.match(
    a.element("category-filters").innerHTML,
    /video[\s\S]*category-count">1/,
  );
});

test("search trims whitespace and finds categories and commit messages", () => {
  const a = app({
    commits: [
      commit("a", [link("alpha")]),
      commit("b", [link("beta", "new", "audio")]),
    ],
  });
  assert.equal(
    a.run('state.searchQuery = "  VIDEO  "; matchingRows().length'),
    1,
  );
  assert.equal(
    a.run('state.searchQuery = "resource changes"; matchingRows().length'),
    2,
  );
});

test("search finds and reveals the previous link for an updated row", () => {
  const updated = {
    ...link("new-site", "updated"),
    relatedLink: "* [old-site](https://old.example.test/resource)",
  };
  const a = app({ commits: [commit("a", [updated])] });

  a.run('state.searchQuery = "old.example.test"; renderCommits()');

  assert.equal(a.run("matchingRows().length"), 1);
  assert.match(
    a.element("commits-container").innerHTML,
    /<details class="change-details"[^>]* open>/,
  );
  assert.match(
    a.element("commits-container").innerHTML,
    /href="https:\/\/old\.example\.test\/resource"/,
  );
});

test("history failure remains visible and retry succeeds with the actual archive month", async () => {
  const a = app({ commits: [] });
  a.element("monthly-toggle").checked = true;
  await a.run("toggleMonthlyView()");
  assert.equal(
    a.element("monthly-message").classList.contains("hidden"),
    false,
  );
  assert.equal(a.element("monthly-retry").hidden, false);
  assert.equal(a.element("monthly-toggle").checked, false);
  a.context.fetch = async () => ({
    ok: true,
    json: async () => ({
      month: "2026-07",
      totalCommits: 1,
      commits: [commit("a", [link("alpha")])],
    }),
  });
  a.element("monthly-toggle").checked = true;
  await a.run("toggleMonthlyView()");
  assert.match(a.element("monthly-message").textContent, /July 2026/);
  assert.equal(a.element("monthly-retry").hidden, true);
  assert.equal(a.run("state.showMonthly"), true);
});

test("unsafe before/after markup is escaped and script URLs are not clickable", () => {
  const item = {
    ...link("<img onerror=alert(1)>", "updated"),
    relatedLink: "* [Old](javascript:alert(1)) <script>alert(1)</script>",
  };
  const a = app({ commits: [commit("a", [item])] });
  a.run("renderCommits()");
  const html = a.element("commits-container").innerHTML;
  assert.match(html, /<summary>What changed\?<\/summary>/);
  assert.doesNotMatch(html, /href="javascript:|<img|<script>/);
  assert.match(html, /&lt;script&gt;/);
});

test("starred links keep their filter signal and render an accessible icon", () => {
  const a = app({
    commits: [
      commit("a", [
        { ...link("alpha"), link: "* ⭐ **[alpha](https://example.com/alpha)**" },
      ]),
    ],
  });
  a.run("renderCommits()");
  const html = a.element("commits-container").innerHTML;
  assert.match(html, /class="resource-marker" role="img" aria-label="Starred source"/);
  assert.doesNotMatch(html, /⭐/);
  const featured = a.run('parseMarkdownLinks("🌟 **[featured](https://example.com/featured)**")');
  assert.match(featured, /aria-label="Featured source"/);
  assert.doesNotMatch(featured, /🌟/);
  assert.equal(a.run('getFilterView().rows.length'), 1);
  assert.equal(a.run('prepareItem(getRows()[0].item, getRows()[0].commit).starred'), true);
});

test("starred filter keeps both FMHY star markers", () => {
  const a = app({
    commits: [
      commit(
        "a",
        [
          link("⭐ alpha"),
          // Real line; FMHY also marks top picks with 🌟.
          { ...link("koto"), link: "* 🌟 **[KotoPlay](https://kotoplay.to/)** or [Anisuge](https://animesuge.cz/)" },
          link("plain"),
        ],
        [link("🌟 old")],
      ),
    ],
  });
  a.run("state.showOnlyStarred = true; renderCommits()");
  assert.equal(a.run("getFilterView().rows.length"), 3);
  assert.equal(a.run("matchingRows({ ignoreType: true }).length"), 3);
  assert.equal(a.element("total-new").textContent, 2);
  assert.equal(a.element("total-removed").textContent, 1);
  assert.doesNotMatch(a.element("commits-container").innerHTML, /plain/);
});

test("Starred includes lost stars in history, counts and previous-link search", () => {
  // fmhy/edit a6074395, mobile
  const aya = {
    link: "* [Aya](https://aya.liriliri.io/) - Device Manager / Controller",
    relatedLink: "* ⭐ **[Aya](https://aya.liriliri.io/)** - Device Manager / Controller",
    source: "mobile", type: "updated", level: "major",
  };
  const lost = { ...link("second", "updated"), relatedLink: "* 🌟 [Old](https://old.example)" };
  const first = commit("a", [aya, link("plain", "updated")]);
  const a = app({ commits: [first] });
  a.context.month = { commits: [first, commit("b", [lost, link("⭐ new")])] };
  a.run('state.monthlyData = month; state.showMonthly = true; state.showOnlyStarred = true; state.currentFilter = "updated"; state.categoryFilter = "video"; renderCommits()');
  assert.equal(a.element("total-updated").textContent, 1);
  assert.equal(a.element("total-new").textContent, 1);
  assert.equal(a.run("getFilterView().categoryCounts.mobile"), 1);
  assert.equal(a.run("matchingRows({ ignoreCategory: true }).length"), 2);
  assert.equal(a.run("matchingRows({ ignoreType: true }).length"), 2);
  assert.equal(a.run("matchingRows().length"), 1);
  a.run('state.searchQuery = "old.example"; renderCommits()');
  const html = a.element("commits-container").innerHTML;
  assert.match(html, /Updated · Star removed/);
  assert.match(html, /<details [^>]*open>/);
  assert.match(html, /Before[\s\S]*Featured source/);
  assert.doesNotMatch(html.split("<details")[0], /resource-marker/);
  assert.doesNotMatch(html.split("<strong>After")[1], /resource-marker/);
});

test("changing star symbols or adding a star never gets a loss badge", () => {
  const a = app({ commits: [commit("a", [
    { ...link("🌟 switched", "updated"), relatedLink: "* ⭐ [Old](https://old.example)" },
    { ...link("⭐ gained", "updated"), relatedLink: "* [Old](https://plain.example)" },
    { ...link("plain"), relatedLink: "* ⭐ [Unrelated](https://other.example)" },
  ])] });
  a.run("state.showOnlyStarred = true; renderCommits()");
  assert.equal(a.run("matchingRows().length"), 2);
  assert.doesNotMatch(a.element("commits-container").innerHTML, /Star removed|Unrelated/);
});

test("storage failures do not prevent application startup or preferences", () => {
  const a = app({ commits: [] });
  a.context.localStorage = {
    getItem() {
      throw new Error("blocked");
    },
    setItem() {
      throw new Error("blocked");
    },
  };
  assert.equal(a.run('readPreference("test")'), null);
  assert.doesNotThrow(() => a.run('writePreference("test", true)'));
});

test("rapid typing renders only the final query after the debounce", async () => {
  const a = app({ commits: [commit("a", [link("alpha"), link("beta")])] });
  let scheduled;
  let pending = 0;
  a.context.setTimeout = (callback) => {
    scheduled = callback;
    pending++;
    return pending;
  };
  a.context.clearTimeout = () => {
    pending = 0;
  };
  a.run(
    'handleSearch({target: {value: "a"}}); handleSearch({target: {value: "alpha"}})',
  );
  assert.equal(a.element("commits-container").innerHTML, "");
  assert.equal(pending, 1);
  scheduled();
  assert.equal(
    (a.element("commits-container").innerHTML.match(/<li /g) || []).length,
    1,
  );
});

test("malformed monthly data fails without enabling history", async () => {
  const a = app({ commits: [] });
  a.context.fetch = async () => ({
    ok: true,
    json: async () => ({ month: "September", commits: [{}] }),
  });
  a.element("monthly-toggle").checked = true;
  await a.run("toggleMonthlyView()");
  assert.equal(a.run("state.showMonthly"), false);
  assert.equal(a.element("monthly-retry").hidden, false);
});

test("page URLs restore, clamp to matching results, and reset when filters change", () => {
  const a = app({ commits: [commit('a', Array.from({ length: 125 }, (_, i) => link(`item${i}`)))] });
  let url;
  a.context.window.history.replaceState = (_, __, value) => { url = value; };
  a.context.window.location.search = '?page=3&starred=0';
  a.run('restoreStateFromUrl(); renderCommits()');
  assert.equal(a.run('state.currentPage'), 3);
  assert.match(url, /page=3/);
  a.run('goToPage(999)');
  assert.equal(a.run('state.currentPage'), 3);
  a.run('setFilter("updated")');
  assert.equal(a.run('state.currentPage'), 1);
  assert.doesNotMatch(url, /page=/);
  a.context.window.location.search = '?page=Infinity';
  a.run('restoreStateFromUrl()');
  assert.equal(a.run('state.currentPage'), 1);
});

test("facet cache survives pagination and invalidates on filters and archive changes", () => {
  const a = app({ commits: [commit('a', [link('alpha'), link('beta', 'updated', 'audio')])] });
  a.run('globalThis.firstView = getFilterView(); state.currentPage = 2');
  assert.equal(a.run('getFilterView() === firstView'), true);
  a.run('state.categoryFilter = "video"');
  assert.equal(a.run('getFilterView() === firstView'), false);
  assert.equal(a.run('getFilterView().rows.length'), 1);
  assert.equal(a.run('getFilterView().categoryCounts.audio'), 1);
  a.context.month = { commits: [commit('b', [], [link('old')])] };
  a.run('state.monthlyData = month; state.showMonthly = true');
  assert.equal(a.run('getFilterView().rows.length'), 2);
  assert.equal(a.run('getFilterView().typeCounts.removed'), 1);
  a.run('state.showMonthly = false');
  assert.equal(a.run('getFilterView().rows.length'), 1);
});

test("history restores a requested page only after the archive is available", async () => {
  const a = app({ commits: [] });
  a.context.fetch = async () => ({ ok: true, json: async () => ({
    month: '2026-09', commits: [commit('a', Array.from({ length: 160 }, (_, i) => link(`item${i}`)))],
  }) });
  a.element('monthly-toggle').checked = true;
  await a.run('toggleMonthlyView({ restorePage: 3 })');
  assert.equal(a.run('state.currentPage'), 3);
  assert.match(a.element('commits-container').innerHTML, /Page 3 of 4/);
});

test("header timestamp shows only the relative time; the full date is the tooltip", () => {
  const updated = new Date(Date.now() - (15 * 60 + 40) * 60 * 1000).toISOString();
  const a = app({ commits: [], lastUpdated: updated });
  a.run("refreshRelativeTimes()");
  const element = a.element("last-updated");
  assert.equal(element.textContent, "15h 40m ago");
  assert.notEqual(element.title, "");
});

test("history toggle reads Historical; its accessible name names the archive month", () => {
  const a = app({ commits: [], archiveMonth: "2026-11" });
  const label = { textContent: "" };
  a.context.document.querySelector = (selector) =>
    selector === ".monthly-toggle-text" ? label : null;
  const attributes = {};
  a.element("monthly-toggle").setAttribute = (name, value) => {
    attributes[name] = value;
  };
  a.run("updateMonthlyToggleUI()");
  assert.equal(label.textContent, "Historical");
  assert.equal(attributes["aria-label"], "Include November 2026 history");
});

test("pagination renders once, below the results", () => {
  const a = app({
    commits: Array.from({ length: 60 }, (_, i) => commit(`c${i}`, [link(`item${i}`)])),
  });
  a.run("renderCommits()");
  const html = a.element("commits-container").innerHTML;
  assert.equal((html.match(/class="pagination"/g) || []).length, 1);
  assert.ok(html.indexOf('class="pagination"') > html.lastIndexOf("<li "));
});

const update = (name, level, source) => ({
  ...link(name, "updated", source),
  relatedLink: `* [${name}](https://example.com/${name}) - old`,
  level,
});

test("minor updates are hidden until asked for; cosmetic ones are never listed", () => {
  const a = app({
    commits: [commit("a", [link("fresh"), update("moved", "cosmetic"), update("mirror", "minor"),
      update("domain", "major"), update("older-data"), update("song", "minor", "audio")])],
  });
  const names = () => a.run('matchingRows().map((row) => row.item.link.match(/\\[(.+?)\\]/)[1]).join()');
  a.run("renderCommits()");
  assert.equal(names(), "fresh,domain,older-data");
  assert.equal(a.element("total-updated").textContent, 2);
  assert.equal(a.element("minor-count").textContent, "(2)");
  a.run('state.categoryFilter = "audio"; renderCommits()');
  assert.equal(a.element("minor-count").textContent, "(1)");
  a.run('state.categoryFilter = "all"; state.currentPage = 3; setShowMinor(true)');
  assert.equal(a.run("state.currentPage"), 1);
  assert.equal(names(), "fresh,mirror,domain,older-data,song");
  assert.equal(a.element("minor-toggle").checked, true);
  assert.equal(a.run("matchingRows({ ignoreType: true }).length"), 5);
});

test("an empty list says how many minor updates are hidden and offers them", () => {
  const a = app({ commits: [commit("a", [update("mirror", "minor")])] });
  a.run("renderCommits()");
  const html = () => a.element("commits-container").innerHTML;
  assert.match(html(), /1 minor update is hidden[\s\S]*data-show-minor/);
  a.run('state.searchQuery = "nothing"; renderCommits()');
  assert.doesNotMatch(html(), /data-show-minor/);
  a.run('state.searchQuery = ""; setShowMinor(true)');
  assert.match(html(), /<li /);
});

test("the minor setting is shared in the URL and overrides the saved preference", () => {
  const a = app({ commits: [] });
  let url;
  a.context.window.history.replaceState = (_, __, value) => { url = value; };
  a.run("setShowMinor(true)");
  assert.match(url, /minor=1/);
  a.context.window.location.search = "?minor=0";
  a.run("restoreStateFromUrl()");
  assert.equal(a.run("state.showMinor"), false);
});

function historyPage(data, search = "") {
  const elements = new Map();
  const context = vm.createContext({
    console, URLSearchParams, AbortSignal, setTimeout, clearTimeout,
    module: {},
    window: { location: { search, pathname: "/history.html" } },
    document: {
      getElementById: (id) => {
        if (!elements.has(id)) elements.set(id, { innerHTML: "", textContent: "", hidden: false });
        return elements.get(id);
      },
    },
    fetch: async () => {
      if (!data) throw new Error("offline");
      return { ok: true, json: async () => data };
    },
  });
  vm.runInContext(
    fs.readFileSync(path.join(__dirname, "../static/history.js"), "utf8"),
    context,
  );
  return { run: (code) => vm.runInContext(code, context), html: (id) => elements.get(id) };
}
const historyData = {
  since: "2024-08-07T12:23:35Z",
  pages: ["video"],
  commits: [["aaaaaaaaaa", "2024-08-07"], ["bbbbbbbbbb", "2025-03-01"], ["cccccccccc", "2026-01-02"]],
  reasons: [["Removed Gone as it <b>shut</b> down.", "jan-2026"]],
  sites: [
    ["Alpha", "https://alpha.new/", 1, [0], [["a", 0], ["u", 1, "https://alpha.old/"]], ["AlphaTV"]],
    ["Gone", "https://gone.example/", 0, [], [["a", 1], ["r", 2, 0]]],
    ["Not Alpha", "https://x.example/", 0, [0], [["a", 2]]],
  ],
};

test("removed addresses are plain text and stated reasons are escaped with their source", async () => {
  const page = historyPage(historyData, "?link=gone.example");
  await page.run("load()");
  const html = page.html("history-results").innerHTML;
  assert.doesNotMatch(html, /href="https:\/\/gone\.example/);
  assert.match(html, /Removed Jan 2, 2026/);
  assert.match(html, /it &lt;b&gt;shut/);
  assert.match(html, /href="https:\/\/fmhy\.net\/posts\/jan-2026"/);
});

test("a reused address gets a plain mention only on its removed history", async () => {
  const data = structuredClone(historyData);
  data.sites[1].push(["Former"], ["linux-macos", "image-tools", "<img>"]);
  data.sites.push(["Another site", "https://gone.example/", 0, [0], [["a", 2]]]);
  const page = historyPage(data, "?q=former");
  await page.run("load()");
  const html = page.html("history-results").innerHTML;
  assert.match(html, /Removed Jan 2, 2026/);
  assert.match(html, /FMHY still links to this address in Linux \/ macOS, Image Tools, &lt;Img&gt;\./);
  assert.doesNotMatch(html, /href="https:\/\/gone\.example|<img/i);
  page.run('window.location.search = "?link=gone.example"; render()');
  const both = page.html("history-results").innerHTML;
  assert.equal(both.match(/class="history-mention"/g).length, 1);
  assert.equal(both.match(/href="https:\/\/gone\.example\//g).length, 1);
});

test("history finds a site by old name or old address and ranks exact names first", async () => {
  const page = historyPage(historyData, "?link=https%3A%2F%2Falpha.old");
  await page.run("load()");
  const html = page.html("history-results").innerHTML;
  assert.match(html, /https:\/\/alpha\.old\/ → https:\/\/alpha\.new\//);
  assert.match(html, /Already listed when tracking began/);
  assert.doesNotMatch(html, /href="https:\/\/alpha\.old/);
  assert.equal(page.run('searchSites(view.sites, "alphatv")[0].name'), "Alpha");
  assert.equal(page.run('searchSites(view.sites, "alpha").map((s) => s.name).join()'), "Alpha,Not Alpha");
  assert.equal(page.run('searchSites(view.sites, "  ").length'), 0);
});

test("history offers a retry when its data cannot be loaded", async () => {
  const page = historyPage(null);
  await page.run("load()");
  assert.equal(page.html("history-retry").hidden, false);
  assert.match(page.html("history-status").textContent, /Could not load/);
});

test("dashboard rows link to history only when the link has one", () => {
  const a = app({ commits: [] });
  const href = (item) => a.run(`renderHistoryLink(${JSON.stringify(item)})`);
  assert.match(href(link("alpha")), /history\.html\?link=example\.com%2Falpha"/);
  assert.equal(href(link("alpha", "new", "unsafe")), "");
  assert.equal(href({ link: "* **Note** - text", source: "video" }), "");
  assert.equal(href({ link: "* ↪️ **[Anime](https://www.reddit.com/r/FREEMEDIAHECKYEAH/wiki/video)**", source: "video" }), "");
});

test("last visit marks commits that landed since, and survives reloads", () => {
  const old = { ...commit("a", [link("old")]), date: "2026-09-01T00:00:00Z" };
  // Written before the last visit but landed after it.
  const late = { ...commit("b", [link("late")]), date: "2026-08-01T00:00:00Z", committed: "2026-09-20T00:00:00Z" };
  const a = app({ commits: [old, late] });
  a.run("var saved = null; readPreference = () => saved; writePreference = (key, value) => { saved = value; }");
  const visit = (commits, now) => a.run(`startVisit(${JSON.stringify(commits)}, ${now})`);
  const hour = 3600000;
  assert.equal(visit([old], 1000), null);
  assert.equal(visit([old], 2000), null);
  const since = visit([late, old], 2000 + hour);
  assert.deepEqual({ ...since }, { seen: Date.parse(old.date), at: 2000 });
  assert.deepEqual({ ...visit([late, old], 2000 + hour + 60000) }, { ...since });
  a.run(`state.lastVisit = ${JSON.stringify(since)}; renderCommits()`);
  assert.equal((a.element("commits-container").innerHTML.match(/Since your last visit/g) || []).length, 1);
  assert.match(a.element("visit-summary").textContent, /^1 change here since your last visit on /);
  a.run(`state.lastVisit = ${JSON.stringify(visit([late, old], 9 * hour))}; renderCommits()`);
  assert.match(a.element("visit-summary").textContent, /^Nothing new here/);
  a.run('saved = "broken"');
  assert.equal(visit([old], 20 * hour), null);
});
