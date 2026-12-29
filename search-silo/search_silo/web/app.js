"use strict";
const TOKEN = document.querySelector("meta[name=silo-token]").content;
const main = document.getElementById("main");
let S = null, tab = "connections", editing = null, props = null, reportSite = null, last = "";
const openSetup = new Set();

/* Everything from the server is added as text nodes, never as HTML. */
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "value") el.value = v;
    else if (k === "checked") el.checked = true;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat(9)) if (kid != null && kid !== false) el.append(kid);
  return el;
}
const btn = (text, fn, o = {}) => h("button", { type: "button", class: "b" + (o.main ? " main" : ""), disabled: o.off, id: o.id, onclick: fn }, text);
const link = (text, url) => h("button", { type: "button", class: "b", onclick: () => popup(url) }, text);
function popup(url) { return window.open(url, "_blank", "popup,width=560,height=720" + (url ? ",noopener" : "")); }
function toast(text) { const t = document.getElementById("toast"); t.textContent = text; t.classList.add("on"); clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove("on"), 5000); }

async function call(path, body) {
  const res = await fetch(path, { method: body ? "POST" : "GET", headers: { "X-Silo-Token": TOKEN, "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  const data = await res.json().catch(() => ({ error: "The app did not answer." }));
  if (!res.ok) throw new Error(data.error || "The app did not answer.");
  return data;
}
async function act(path, body, ok) {
  try { const r = await call(path, body || {}); if (ok) toast(typeof ok === "function" ? ok(r) : ok); await refresh(true); return r; }
  catch (e) { toast(e.message); await refresh(true); return null; }
}

/* ---------- connections */
async function signIn(id) {
  const win = popup("");                       // opened now, while the click still counts
  if (!win) return toast("Your browser blocked the sign-in window. Allow pop-ups for this page.");
  try { const r = await call("/api/sign-in", { id }); win.location = r.url; }
  catch (e) { win.close(); toast(e.message); }
}
function addKey(c) {
  if (c.page) popup(c.page);
  act("/api/add-key", { id: c.id }, "A small window on your desktop is waiting for the key.");
}
function status(c) {
  if (c.busy) return ["warn", c.busy];
  if (c.sign_in_broken) return ["bad", "Sign in again"];
  if (!c.connected) return ["", c.signed_in ? "Key still needed" : "Not connected"];
  if (c.tests.some(t => t.status === "fail")) return ["bad", "Not working"];
  if (c.tests.length) return ["good", "Working"];
  return ["good", c.how === "builtin" ? "Ready" : "Connected, not tested"];
}
const NAMES = { gsc: "Search Console", psi: "PageSpeed", crux: "Chrome UX Report", kg: "Knowledge Graph", features: "AI Overviews", serpapi: "Results", dfs_keywords: "Volumes", backlinks: "Backlinks" };
function row(c) {
  const [cls, text] = status(c), a = [];
  if (c.how === "oauth") {
    if (c.needs_client) a.push(btn(openSetup.has(c.id) ? "Hide setup" : "Set up sign-in", () => { openSetup.has(c.id) ? openSetup.delete(c.id) : openSetup.add(c.id); draw(true); }, { main: c.id !== "google_ads" }));
    else a.push(btn(c.signed_in ? "Sign in again" : "Sign in", () => signIn(c.id), { main: !c.signed_in }));
    if (c.id === "google_ads" && !c.keys_present) a.push(btn("Add developer token", () => addKey(c), { off: !!c.busy }));
    if (c.id === "bing" && !c.connected) a.push(btn("Use a key", () => addKey(c), { off: !!c.busy }));
  } else if (c.how === "key") a.push(btn(c.connected ? "Replace key" : "Add key", () => addKey(c), { main: !c.connected, off: !!c.busy }));
  else if (c.how === "generated" && !c.connected) a.push(btn("Create key", () => act("/api/generate-key"), { main: true }));
  if (c.connected && c.id !== "indexnow") a.push(btn("Test", () => {
    if (/paid|quota/i.test(c.cost) && !confirm(`Testing ${c.title} makes a real request, which your account is charged for or counts against your quota. Test it?`)) return;
    act("/api/test", { id: c.id });
  }, { off: !!c.busy }));
  if ((c.signed_in || c.keys_present) && c.how !== "builtin") a.push(btn("Remove", () => confirm(`Remove ${c.title} from this app?`) && act("/api/disconnect", { id: c.id }, "Removed.")));
  const bad = c.tests.filter(t => t.status !== "pass" && t.detail);
  return h("div", { class: "row" },
    h("div", {}, h("h3", {}, c.title), h("p", { class: "soft" }, c.gives, ". ", c.cost, ".")),
    h("div", { class: "st " + cls }, text),
    h("div", { class: "actions" }, a),
    c.message && h("p", { class: "note bad full" }, c.message),
    bad.map(t => h("p", { class: "note full " + (t.status === "fail" ? "bad" : "warn") }, (NAMES[t.name] ? NAMES[t.name] + ": " : "") + t.detail)),
    c.signed_in && c.expires_at && h("p", { class: "note warn full" }, `This sign-in ends on ${new Date(c.expires_at * 1000).toLocaleDateString()}. To make it last, set your Google consent screen to "In production".`),
    c.public_key && h("p", { class: "note soft full" }, "Put a text file on your site named ", h("code", {}, c.public_key + ".txt"), " that contains only ", h("code", {}, c.public_key)),
    openSetup.has(c.id) && c.needs_client && h("div", { class: "full" }, c.id === "bing" ? bingSetup() : googleSetup()));
}
function googleSetup() {
  const file = h("input", { type: "file", accept: ".json,application/json", hidden: true, onchange: async e => { const f = e.target.files[0]; if (f) await act("/api/google-client", { text: await f.text() }, "Saved. Now press Sign in."); } });
  return h("div", { class: "setup" }, h("p", {}, "Google needs to know this app once. It takes about three minutes and covers Search Console and Google Ads."),
    h("ol", {},
      h("li", {}, "Pick a Google Cloud project and turn on the Search Console API. ", link("Open", "https://console.cloud.google.com/apis/library/searchconsole.googleapis.com")),
      h("li", {}, "Set up the consent screen. Choose Internal if you can; otherwise External, and add yourself as a test user. ", link("Open", "https://console.cloud.google.com/auth/overview")),
      h("li", {}, "Create a client of type Desktop app and download its JSON file. ", link("Open", "https://console.cloud.google.com/auth/clients/create"))),
    h("div", { class: "actions left" }, btn("Use the file in Downloads", () => act("/api/google-client", {}, r => `Saved from ${r.file}. Now press Sign in.`), { main: true }), btn("Choose the file", () => file.click()), file));
}
function bingSetup() {
  return h("div", { class: "setup" }, h("p", {}, "Bing needs to know this app once."),
    h("ol", {},
      h("li", {}, "In Bing Webmaster Tools open Settings, API access, OAuth client. ", link("Open", "https://www.bing.com/webmasters/")),
      h("li", {}, "Use this redirect address exactly: ", h("code", {}, S.bing_redirect)),
      h("li", {}, "Enter the client ID and secret it gives you in the desktop window.")),
    h("div", { class: "actions left" }, btn("Enter client ID and secret", () => act("/api/bing-client", {}, "A small window on your desktop is waiting."), { main: true })),
    h("p", { class: "note soft" }, "If Bing refuses that address, use a key instead."));
}
function cloudPanel() {
  const c = S.cloud, out = [];
  if (!c.available) return h("p", { class: "note soft" }, "Google Cloud CLI is not installed here, so keys stored in Google Cloud cannot be brought in.");
  if (c.busy) out.push(h("p", { class: "st warn" }, c.busy + "\u2026"));
  else if (!c.account) out.push(h("div", { class: "actions left" }, btn("Sign in to Google Cloud", () => act("/api/cloud/sign-in"), { main: true }), btn("I am already signed in", () => act("/api/cloud/check"))));
  else {
    const p = h("input", { type: "text", id: "project", value: c.project || "", "aria-label": "Google Cloud project ID", spellcheck: "false" });
    out.push(h("p", { class: "soft" }, "Signed in as " + c.account), h("div", { class: "inline" }, p, btn("Find stored keys", () => act("/api/cloud/find", { project: p.value }), { main: !c.found }), btn("Switch account", () => act("/api/cloud/sign-in"))));
    if (c.found && !c.found.length) out.push(h("p", { class: "note soft" }, "No keys this app can use are stored in that project."));
    if (c.found && c.found.length) {
      const ticks = c.found.map(n => h("label", { class: "tick" }, h("input", { type: "checkbox", value: n, checked: true }), n));
      out.push(h("div", { class: "found" }, ticks), h("div", { class: "actions left" }, btn("Use these keys", () => act("/api/cloud/import", { names: ticks.map(t => t.firstChild).filter(i => i.checked).map(i => i.value) }), { main: true })));
    }
  }
  if (c.message) out.push(h("p", { class: "note" }, c.message));
  return h("div", { class: "stack" }, out);
}
function viewConnections() {
  const n = S.connections.filter(c => c.connected).length, oauth = S.connections.filter(c => c.how === "oauth"), rest = S.connections.filter(c => c.how !== "oauth");
  return [h("h1", {}, "Connections"), h("p", { class: "lead" }, `${n} of ${S.connections.length} connected. ${S.protection}.`),
    h("div", { class: "panel pad" }, h("h3", {}, "Bring in keys you already have"), h("p", { class: "soft" }, "Sign in to Google Cloud once and choose which stored keys this app may use. It only reads them."), cloudPanel(),
      S.env_file.length > 0 && h("p", { class: "note" }, `Also found in this project's .env file: ${S.env_file.join(", ")}. `, btn("Use these", () => act("/api/import-env", {}, r => `${r.saved.length} keys saved.`)))),
    h("h2", {}, "Sign in with your browser"), h("div", { class: "panel" }, oauth.map(row)),
    h("h2", {}, "Services that use a key"), h("p", { class: "soft" }, "These offer no browser sign-in for apps. Add key opens the service's own page and a small desktop window for the key, so it never passes through this page."),
    h("div", { class: "panel" }, rest.map(row)),
    h("div", { class: "actions left" }, btn("Test all free connections", () => act("/api/test", {}))),
    h("details", {}, h("summary", {}, "Not available from any provider"), h("ul", {}, S.unavailable.map(u => h("li", {}, u.name.replaceAll("_", " ") + ": " + u.reason))))];
}

/* ---------- sites */
const STEPS = { import_gsc: "Search Console data", import_bing: "Bing data", site_audit: "Check your pages", research: "Results and competitors", volumes: "Search volumes", serp_features: "AI Overviews", backlinks: "Backlinks", ai_access: "AI crawler access", ai_citations: "AI answer citations", export_briefs: "Research briefs" };
async function edit(site) {
  editing = site || { domain: "", keywords: [], engines: ["google"], steps: S.options.steps, country: "gb", language: "en", use_search_console_queries: 0, site_audit_limit: 50 };
  props = { google: [], bing: [] }; draw(true);
  const mine = editing;
  try { props = await call("/api/properties"); } catch (e) { return; }      // lists stay empty
  if (editing !== mine || tab !== "sites") return;
  const put = (id, list, value) => { const old = document.getElementById(id), el = select(id, list, old.value || value, list.length ? "None" : old.options[0].textContent); old.replaceWith(el); };
  put("gsc", props.google, mine.search_console_site); put("bsite", props.bing, mine.bing_site);   // only these two: typed text stays
}
const field = (label, el, cls) => h("div", { class: cls }, h("label", { for: el.id }, label), el);
function select(id, options, value, none) {
  const list = [...new Set([...options, value].filter(Boolean))];
  const el = h("select", { id }, none && h("option", { value: "" }, none), list.map(o => h("option", { value: o }, o)));
  el.value = value || ""; return el;
}
function readForm() {
  const v = id => document.getElementById(id).value, ticks = n => [...document.querySelectorAll(`input[name=${n}]:checked`)].map(i => i.value);
  return { was: editing.domain, domain: v("domain"), search_console_site: v("gsc"), bing_site: v("bsite"), country: v("country"), language: v("language"), keywords: v("keywords").split("\n"), use_search_console_queries: +v("topq"), site_audit_limit: +v("pages") || 50, engines: ticks("engine"), steps: ticks("step") };
}
function viewSites() {
  if (editing) {
    const s = editing, tick = (name, val, text, on) => h("label", { class: "tick" }, h("input", { type: "checkbox", name, value: val, checked: on }), text);
    return [h("h1", {}, s.domain ? s.domain : "Add a site"), h("div", { class: "panel pad" }, h("div", { class: "grid" },
      field("Site address", h("input", { type: "text", id: "domain", value: s.domain, placeholder: "example.com" }), "wide"),
      field("Search Console property", select("gsc", props.google, s.search_console_site, props.google.length ? "None" : "Sign in to Search Console to choose")),
      field("Bing site", select("bsite", props.bing, s.bing_site, props.bing.length ? "None" : "Connect Bing to choose")),
      field("Country", select("country", S.options.countries, s.country || "gb")), field("Language", select("language", S.options.languages, s.language || "en")),
      field("Keywords, one per line", h("textarea", { id: "keywords", value: (s.keywords || []).join("\n") }), "wide"),
      field("Also use your top Search Console queries", h("input", { type: "number", id: "topq", min: 0, max: 500, value: s.use_search_console_queries || 0 })),
      field("Pages to check on your site", h("input", { type: "number", id: "pages", min: 1, max: 2000, value: s.site_audit_limit || 50 })),
      h("div", { class: "wide" }, h("label", {}, "Search engines"), S.options.engines.map(e => tick("engine", e, e, s.engines.includes(e)))),
      h("div", { class: "wide" }, h("label", {}, "What each run does"), S.options.steps.map(x => tick("step", x, STEPS[x] || x, s.steps.includes(x))))),
      h("div", { class: "actions" }, btn("Cancel", () => { editing = null; draw(true); }), btn("Save site", async () => { const f = readForm(); if (!f.steps.length) return toast("Choose at least one thing for the run to do."); try { await call("/api/site", f); editing = null; toast("Saved."); await refresh(true); } catch (e) { toast(e.message); } }, { main: true })))];
  }
  return [h("h1", {}, "Sites"), h("p", { class: "lead" }, "Each site keeps its own keywords and results."),
    S.sites.length ? h("div", { class: "panel" }, S.sites.map(s => h("div", { class: "row" }, h("div", {}, h("h3", {}, s.domain), h("p", { class: "soft" }, `${s.keywords.length} keywords` + (s.use_search_console_queries ? ` plus top ${s.use_search_console_queries} queries` : "") + `, ${s.engines.join(", ")}`)), h("div", { class: "st" }, s.search_console_site ? "Search Console linked" : ""),
      h("div", { class: "actions" }, btn("Edit", () => edit(s)), btn("Remove", () => confirm(`Remove ${s.domain}? Its collected data stays on this computer.`) && act("/api/site/delete", { domain: s.domain })))))) : null,
    h("div", { class: "actions left" }, btn("Add a site", () => edit(null), { main: !S.sites.length }))];
}

/* ---------- runs */
async function run(domain) {
  try {
    const e = await call("/api/estimate", { domain });
    const cost = e.total ? `This makes up to ${e.total} requests to paid or limited services:\n` + e.lines.map(l => `\u2022 ${l.requests} ${l.what}`).join("\n") + "\n\nStart the run?" : null;
    if (cost && !confirm(cost)) return;
    await act("/api/run", { domain });
  } catch (e) { toast(e.message); }
}
const WORD = { ok: ["good", "Done"], error: ["bad", "Failed"], not_configured: ["warn", "Not connected"], skipped: ["", "Skipped"], running: ["warn", "Running"], waiting: ["", "Waiting"] };
const HELP = { import_gsc: "Connect Google Search Console.", import_bing: "Connect Bing Webmaster Tools.", research: "Connect Serper, SerpApi or Brave Search.", volumes: "Connect Google Ads or DataForSEO.", serp_features: "Connect SerpApi.", backlinks: "Connect DataForSEO.", ai_citations: "Connect OpenAI, Perplexity or Gemini." };
const SKIP = { "no search_console_site configured": "Choose a Search Console property for this site.", "no bing_site configured": "Choose a Bing site for this site.", "no keywords": "Add keywords to this site.", "no SERP snapshots in the database yet; run research first": "No search results collected yet." };
const explain = t => t.status === "not_configured" ? HELP[t.name] || t.detail : t.status === "skipped" ? SKIP[t.detail] || t.detail : t.detail;
const runTable = r => r.sites.map(s => h("div", {}, h("h3", {}, s.domain), h("table", {}, h("tbody", {}, s.steps.map(t => h("tr", {}, h("td", {}, STEPS[t.name] || t.name), h("td", {}, h("span", { class: "st " + (WORD[t.status] || [""])[0] }, (WORD[t.status] || ["", t.status])[1])), h("td", { class: "soft d" }, explain(t))))))));
function viewRuns() {
  const live = S.run && S.run.running, cur = S.schedule || "", isEvery = cur.startsWith("every:");
  const freq = h("select", { id: "freq", "aria-label": "Schedule frequency" },
    h("option", { value: "every:15" }, "Every 15 minutes"),
    h("option", { value: "every:30" }, "Every 30 minutes"),
    h("option", { value: "every:60" }, "Every 60 minutes"),
    h("option", { value: "daily" }, "Once a day at\u2026"));
  freq.value = isEvery ? cur : "daily";
  const time = h("input", { type: "time", id: "at", value: !isEvery && cur ? cur : "07:00", "aria-label": "Time of the daily run" });
  time.style.display = freq.value === "daily" ? "" : "none";
  freq.onchange = () => { time.style.display = freq.value === "daily" ? "" : "none"; };
  const desc = !cur ? "Run all sites automatically while this computer is on. Paid services are used each time."
    : isEvery ? `All sites run every ${cur.split(":")[1]} minutes while this computer is on and you are signed in. Paid services are used each time.`
    : `All sites run daily at ${cur}, while this computer is on and you are signed in.`;
  return [h("h1", {}, "Runs"), h("p", { class: "lead" }, "A run collects fresh data, checks competitors and writes the research briefs."),
    S.sites.length ? h("div", { class: "actions left" }, live ? btn("Stop after this step", () => act("/api/run/stop", {}, "Stopping after the current step.")) : S.sites.map((s, i) => btn("Run " + s.domain, () => run(s.domain), { main: i === 0 }))) : h("p", {}, "Add a site first. ", btn("Add a site", () => { go("sites"); edit(null); })),
    S.run && [h("h2", {}, live ? "Running now" : "Latest run"), h("div", { class: "panel pad" }, runTable(S.run))],
    h("h2", {}, "Automatic schedule"), h("div", { class: "panel pad" }, S.can_schedule ? [h("p", { class: "soft" }, desc), h("div", { class: "inline" }, freq, time, btn(cur ? "Update schedule" : "Turn on", () => act("/api/schedule", { at: freq.value === "daily" ? time.value : freq.value }, "Schedule saved.")), cur && btn("Turn off", () => act("/api/schedule", { at: null }, "Schedule is off.")))] : h("p", { class: "soft" }, "The automatic schedule is available on Windows only.")),
    S.history.length > 0 && [h("h2", {}, "Earlier runs"), S.history.slice(0, 10).map(r => h("details", {}, h("summary", {}, new Date(r.started_at).toLocaleString() + (r.stopped ? ", stopped" : "")), h("div", { class: "panel pad" }, runTable(r))))]];
}

/* ---------- report */
let briefs = [];
async function loadBriefs() { try { briefs = await call("/api/briefs/" + reportSite); } catch (e) { briefs = []; } if (tab === "report") draw(true); }
async function saveBrief(name) {
  const res = await fetch(`/api/briefs/${reportSite}/${name}`, { headers: { "X-Silo-Token": TOKEN } });
  if (!res.ok) return toast("That brief could not be opened.");
  const a = h("a", { href: URL.createObjectURL(await res.blob()), download: name }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
function viewReport() {
  if (!S.sites.length) return [h("h1", {}, "Report"), h("p", { class: "lead" }, "Add a site and run it to see where it stands.")];
  if (!S.sites.some(s => s.domain === reportSite)) { reportSite = S.sites[0].domain; loadBriefs(); }
  const pick = select("site", S.sites.map(s => s.domain), reportSite); pick.setAttribute("aria-label", "Site");
  pick.onchange = () => { reportSite = pick.value; briefs = []; draw(true); loadBriefs(); };
  return [h("h1", {}, "Report"), h("div", { class: "inline head" }, pick), h("iframe", { src: "/report/" + reportSite, title: "Report for " + reportSite, sandbox: true }),
    h("h2", {}, "Research briefs"), briefs.length ? h("div", { class: "actions left" }, briefs.filter(b => b !== "index.json").map(b => btn(b, () => saveBrief(b)))) : h("p", { class: "soft" }, "Briefs appear here after a run that finds results.")];
}

/* ---------- drawing */
const VIEWS = { connections: viewConnections, sites: viewSites, runs: viewRuns, report: viewReport };
function draw(force) {
  if (!S) return;
  const now = JSON.stringify([tab, S]);
  if (!force && (now === last || (tab === "sites" && editing) || tab === "report" || main.contains(document.activeElement) && /INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName))) return;
  last = now;
  const y = scrollY, d = [...main.querySelectorAll("details")].map(x => x.open);
  const f = [...main.querySelectorAll("button")].indexOf(document.activeElement);
  main.replaceChildren(...VIEWS[tab]().flat(9).filter(Boolean));
  main.querySelectorAll("details").forEach((x, i) => { x.open = !!d[i]; });
  if (f >= 0) main.querySelectorAll("button")[f]?.focus({ preventScroll: true });
  scrollTo(0, y);
  document.querySelectorAll("nav [data-tab]").forEach(b => b.dataset.tab === tab ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"));
}
function go(t) { tab = t; if (t !== "sites") editing = null; if (t === "report" && reportSite) loadBriefs(); draw(true); scrollTo(0, 0); }
async function refresh(force) {
  try { S = await call("/api/state"); draw(force); }
  catch (e) { if (!refresh.down) { refresh.down = true; clearInterval(timer); main.replaceChildren(h("h1", {}, "Search Silo is closed"), h("p", { class: "lead" }, "Open it again from its icon, then reload this page.")); } }
}
document.querySelectorAll("nav [data-tab]").forEach(b => b.addEventListener("click", () => go(b.dataset.tab)));
document.getElementById("quit").addEventListener("click", async () => { if (confirm("Close Search Silo?" + (S && S.run && S.run.running ? " The current run will stop." : ""))) { try { await call("/api/quit", {}); } catch (e) { /* closing */ } setTimeout(refresh, 900); } });
const timer = setInterval(() => refresh(false), 2000);
refresh(true);
