"use strict";
const API = (window.BIZBOT_API || "").replace(/\/$/, "");
const S = { token: sessionStorage.getItem("bb_token"), role: sessionStorage.getItem("bb_role"), email: sessionStorage.getItem("bb_email"),
            ownTenant: sessionStorage.getItem("bb_tenant"), tenantId: sessionStorage.getItem("bb_pick"), tab: "overview", timer: null };
const $app = document.getElementById("app");
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function animateView() {
  if (!window.gsap || reducedMotion) return;
  const targets = $app.querySelectorAll(".side, main > h1, main > .grid, main > .card, main > div > .card");
  if (targets.length) window.gsap.from(targets, { y: 12, opacity: 0, duration: 0.38, ease: "power2.out", stagger: 0.045, clearProps: "transform,opacity" });
}

// Safe DOM builder: text is always inserted as text nodes, never HTML (conversations contain untrusted input).
function h(tag, props, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (k === "class") e.className = v; else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v === true) e.setAttribute(k, ""); else if (v !== false && v != null) e.setAttribute(k, v);
  }
  for (const c of kids.flat()) if (c != null && c !== false) e.append(c.nodeType ? c : document.createTextNode(String(c)));
  return e;
}
function toast(msg, bad) { const t = document.getElementById("toast"); t.textContent = msg; t.className = "show" + (bad ? " bad" : ""); clearTimeout(t._t); t._t = setTimeout(() => (t.className = ""), 3500); }
const fmt = (d) => (d ? new Date(d).toLocaleString() : "—");
const pill = (s) => h("span", { class: "pill " + s }, s);

async function checkApiHealth(timeoutMs = 5000) {
  const ctrl = new AbortController();
  const id = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const r = await fetch(API + "/health", { signal: ctrl.signal });
    return r.ok;
  } catch (_) {
    return false;
  } finally {
    clearTimeout(id);
  }
}

async function api(path, { method = "GET", body, form, raw } = {}) {
  const url = new URL(API + path, location.origin);
  if (S.role === "super_admin" && S.tenantId && !path.startsWith("/api/admin")) url.searchParams.set("tenant_id", S.tenantId);
  const headers = {}; if (S.token) headers.Authorization = "Bearer " + S.token;
  if (body) headers["Content-Type"] = "application/json";
  let res;
  try { res = await fetch(url, { method, headers, body: form || (body ? JSON.stringify(body) : undefined) }); }
  catch (e) {
    if (API && await checkApiHealth(4000)) {
      throw new Error(`API is online, but CORS blocked ${location.origin}. Add "${location.origin}" to Render's DASHBOARD_ORIGINS env var and redeploy.`);
    }
    throw new Error(`Couldn't connect to the API (${API || location.origin}). If the Render free-tier service was idle, wait ~30–60s for it to wake up and try again.`);
  }
  if (res.status === 401 && S.token) { logout(); throw new Error("Session expired. Sign in again."); }
  if (!res.ok) { let d = res.statusText; try { const j = await res.json(); d = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch (_) {} throw new Error(d); }
  return raw ? res : res.json();
}
const act = async (fn, ok) => { try { const r = await fn(); if (ok) toast(ok); return r; } catch (e) { toast(e.message, true); } };

function logout() { sessionStorage.clear(); Object.assign(S, { token: null, role: null, tenantId: null }); clearInterval(S.timer); route(); }

// ------------------------------------------------------------------ login
function loginView() {
  const email = h("input", { type: "email", autocomplete: "username", required: true }), pw = h("input", { type: "password", autocomplete: "current-password", required: true });
  const apiStatus = h("p", { class: "muted api-status" }, "Checking API connection…");
  const form = h("form", { class: "card login", onsubmit: async (ev) => {
    ev.preventDefault();
    const r = await act(() => api("/api/auth/login", { method: "POST", body: { email: email.value, password: pw.value } }));
    if (!r) return;
    sessionStorage.setItem("bb_token", r.token); sessionStorage.setItem("bb_role", r.role); sessionStorage.setItem("bb_email", r.email); sessionStorage.setItem("bb_tenant", r.tenant_id || "");
    Object.assign(S, { token: r.token, role: r.role, email: r.email, ownTenant: r.tenant_id, tenantId: null }); route();
  } }, h("h1", {}, "Sign in"), h("p", { class: "muted" }, "The server sleeps when idle, so the first sign-in can take up to a minute."), apiStatus,
    h("label", {}, "Email"), email, h("label", {}, "Password"), pw, h("p", {}, h("button", { class: "primary", type: "submit" }, "Sign in")));
  const demoCard = h("div", { class: "card login-demo" },
    h("h2", {}, "Live Demo Sample Site"),
    h("p", { class: "muted" }, "Test the embedded BizBot widget on a sample local business website (Tandoor & Table) without signing in."),
    h("a", { class: "btn-link", href: "/demo.html" }, "Open Live Sample Site →"));
  $app.replaceChildren(h("div", { class: "login-wrap" }, form, demoCard));
  animateView();
  checkApiHealth(12000).then((ok) => {
    apiStatus.textContent = ok
      ? `API ready (${API || location.origin})`
      : `API is waking up or unreachable (${API || location.origin}). Try again in 30–60s.`;
    apiStatus.classList.toggle("ok", ok);
  });
}

// ------------------------------------------------------------------ super admin
async function tenantsView() {
  const wrap = h("main", {}, h("h1", {}, "Clients"));
  const list = h("div", {});
  const name = h("input", { placeholder: "Business name", required: true }), type = h("select", {}, ["gym", "clinic", "coaching", "real_estate", "other"].map((t) => h("option", { value: t }, t.replace("_", " "))));
  const owner = h("input", { type: "email", placeholder: "Owner email (lead alerts)" }), aem = h("input", { type: "email", placeholder: "Client login email" }), apw = h("input", { type: "text", placeholder: "Client login password (8+ chars)" });
  const create = h("form", { class: "card", onsubmit: async (ev) => {
    ev.preventDefault();
    const r = await act(() => api("/api/admin/tenants", { method: "POST", body: { name: name.value, business_type: type.value, owner_email: owner.value, admin_email: aem.value || null, admin_password: apw.value || null } }), "Client created");
    if (r) tenantsView();
  } }, h("h2", {}, "Add a client"), h("div", { class: "row" }, h("div", { class: "grow" }, name), h("div", {}, type)), h("div", { class: "row", style: "margin-top:.5rem" }, h("div", { class: "grow" }, owner), h("div", { class: "grow" }, aem), h("div", { class: "grow" }, apw)), h("p", {}, h("button", { class: "primary" }, "Create client")));
  wrap.append(create, h("div", { class: "card" }, h("h2", {}, "All clients"), list));
  $app.replaceChildren(shell(wrap, true));
  animateView();
  const tenants = await act(() => api("/api/admin/tenants")) || [];
  list.replaceChildren(tenants.length ? h("table", {}, h("thead", {}, h("tr", {}, ["Name", "Type", "Last crawled", ""].map((x) => h("th", {}, x)))), h("tbody", {}, tenants.map((t) => h("tr", {},
    h("td", {}, t.name, h("div", { class: "muted" }, t.slug)), h("td", {}, t.business_type), h("td", {}, fmt(t.last_crawled_at)),
    h("td", {}, h("button", { onclick: () => { S.tenantId = t.id; sessionStorage.setItem("bb_pick", t.id); S.tab = "overview"; route(); } }, "Open"), " ",
      h("button", { class: "danger", onclick: async () => { if (confirm(`Delete ${t.name} and all its data?`)) { await act(() => api("/api/admin/tenants/" + t.id, { method: "DELETE" }), "Deleted"); tenantsView(); } } }, "Delete")))))) : h("p", { class: "muted" }, "No clients yet. Add your first one above."));
}

// ------------------------------------------------------------------ shell
const TABS = [["overview", "Overview"], ["knowledge", "Knowledge"], ["faqs", "FAQs"], ["conversations", "Conversations"], ["leads", "Leads"], ["settings", "Settings"]];
function shell(content, tenantsPage) {
  const nav = h("nav", { class: "side" }, h("div", { class: "brand" }, "BizBot"), h("div", { class: "who" }, S.email));
  if (S.role === "super_admin") nav.append(h("button", { "aria-current": tenantsPage ? "page" : null, onclick: () => { S.tenantId = null; sessionStorage.removeItem("bb_pick"); route(); } }, "All clients"));
  if (!tenantsPage) TABS.forEach(([k, label]) => nav.append(h("button", { "aria-current": S.tab === k ? "page" : null, onclick: () => { S.tab = k; route(); } }, label)));
  nav.append(h("div", { class: "spacer" }), h("button", { onclick: logout }, "Sign out"));
  return h("div", { class: "shell" }, nav, content);
}

async function tenantView() {
  clearInterval(S.timer);
  const body = h("main", {}, h("p", { class: "muted" }, "Loading…"));
  $app.replaceChildren(shell(body));
  animateView();
  const t = await act(() => api("/api/tenant"));
  if (!t) return;
  const views = { overview, knowledge, faqs, conversations, leads, settings };
  body.replaceChildren(h("h1", {}, t.name), await views[S.tab](t));
  animateView();
}

// ------------------------------------------------------------------ overview
async function overview(t) {
  const s = await api("/api/stats"), kb = await api("/api/kb");
  const widgetUrl = window.BIZBOT_WIDGET_URL || location.origin + "/widget.js";
  const apiBase = API || location.origin;
  const snippet = `<script src="${widgetUrl}" data-key="${t.api_key}" data-api="${apiBase}" defer></` + `script>`;
  const demoHref = `/demo.html?key=${encodeURIComponent(t.api_key)}&api=${encodeURIComponent(apiBase)}&name=${encodeURIComponent(t.name)}`;
  return h("div", {}, h("div", { class: "grid" }, [["Conversations (7 days)", s.conversations_7d], ["Messages (7 days)", s.messages_7d], ["Leads (7 days)", s.leads_7d], ["Leads total", s.leads_total], ["Messages today", `${s.messages_24h} / ${s.daily_cap}`], ["Knowledge chunks", kb.chunks]].map(([l, v]) => h("div", { class: "stat" }, h("b", {}, v), l))),
    h("div", { class: "card", style: "margin-top:1.1rem" }, h("h2", {}, "Add the chatbot to any website"), h("p", { class: "muted" }, "This framework-independent script works on HTML sites, CMS platforms, and React or other web apps. Add it to the site-wide footer or root layout wherever custom scripts are allowed."), h("pre", {}, snippet),
      h("div", { class: "row" },
        h("button", { onclick: () => navigator.clipboard.writeText(snippet).then(() => toast("Copied")) }, "Copy snippet"),
        h("a", { class: "btn-link", href: demoHref, target: "_blank", rel: "noopener" }, "Test on Live Sample Site →"))),
    h("div", { class: "card" }, h("h2", {}, "WhatsApp"), h("p", {}, "Webhook URL: ", h("code", {}, apiBase + "/webhooks/whatsapp")), h("p", { class: "muted" }, t.whatsapp_phone_number_id ? "Connected to phone number ID " + t.whatsapp_phone_number_id : "Not connected. Add the phone number ID and token in Settings.")));
}

// ------------------------------------------------------------------ knowledge
async function knowledge(t) {
  const wrap = h("div", {});
  const [sources, jobs, kb] = await Promise.all([api("/api/sources"), api("/api/crawl/jobs"), api("/api/kb")]);
  const running = jobs.some((j) => ["queued", "running"].includes(j.status));
  const consent = h("input", { type: "checkbox", checked: t.consent_scraping });
  consent.addEventListener("change", () => act(() => api("/api/tenant", { method: "PATCH", body: { consent_scraping: consent.checked } }), consent.checked ? "Consent recorded" : "Consent removed"));
  const url = h("input", { type: "url", placeholder: "https://clientwebsite.com", required: true }), stype = h("select", {}, [["website", "Website (crawl)"], ["page", "Single page"], ["gsheet", "Google Sheet (public)"], ["gdoc", "Google Doc (public)"]].map(([v, l]) => h("option", { value: v }, l)));
  const build = h("button", { class: "primary", disabled: running || !sources.length }, running ? "Crawling…" : (kb.chunks ? "Re-scrape now" : "Build knowledge base"));
  build.onclick = async () => { if (await act(() => api("/api/crawl", { method: "POST" }), "Crawl started")) tenantView(); };
  const upload = h("input", { type: "file", accept: ".pdf,.docx,.txt,.md" });
  upload.addEventListener("change", async () => { const f = new FormData(); f.append("file", upload.files[0]); if (await act(() => api("/api/sources/upload", { method: "POST", form: f }), "File added")) tenantView(); });
  const nt = h("input", { placeholder: "Title, e.g. Refund policy" }), nx = h("textarea", { placeholder: "Paste any text the bot should know" });
  const info = h("textarea", { style: "min-height:160px", class: "mono" }); info.value = JSON.stringify(kb.business_info || {}, null, 2);
  const lastJob = jobs[0];
  wrap.append(
    h("div", { class: "card" }, h("h2", {}, "Sources"), h("label", { class: "inline" }, consent, h("span", {}, "I own this website or have the owner's permission to scrape it. The crawler also obeys robots.txt.")),
      sources.length ? h("table", {}, h("thead", {}, h("tr", {}, ["Source", "Status", "Chunks", ""].map((x) => h("th", {}, x)))), h("tbody", {}, sources.map((s) => h("tr", {}, h("td", {}, s.name || s.url, h("div", { class: "muted" }, s.type), s.last_error && h("div", { class: "muted" }, s.last_error)), h("td", {}, pill(s.status)), h("td", {}, s.chunks), h("td", {}, h("button", { class: "danger", onclick: async () => { if (confirm("Remove this source and its knowledge?")) { await act(() => api("/api/sources/" + s.id, { method: "DELETE" })); tenantView(); } } }, "Remove")))))) : h("p", { class: "muted" }, "Add the client's website to get started."),
      h("form", { class: "row", style: "margin-top:.8rem", onsubmit: async (ev) => { ev.preventDefault(); if (await act(() => api("/api/sources", { method: "POST", body: { type: stype.value, url: url.value } }), "Source added")) tenantView(); } }, h("div", {}, stype), h("div", { class: "grow" }, url), h("button", { type: "submit" }, "Add source"),
        h("button", { type: "button", onclick: () => { stype.value = "page"; url.value = location.origin + "/demo.html"; toast("Sample site URL filled — click Add source"); } }, "Use sample site"))),
    h("div", { class: "card" }, h("h2", {}, "Build"), h("p", { class: "muted" }, `${kb.pages} pages · ${kb.chunks} chunks · last updated ${fmt(kb.last_crawled_at)}. Re-crawls run weekly automatically if enabled.`), build,
      lastJob && h("div", { style: "margin-top:.9rem" }, h("div", {}, pill(lastJob.status), " ", `${lastJob.pages_done}/${lastJob.pages_found || "?"} pages · +${lastJob.chunks_added} new · ${lastJob.chunks_reused} unchanged · ${lastJob.chunks_removed} removed · ${lastJob.faqs_generated} FAQ drafts`),
        running && h("progress", { max: Math.max(lastJob.pages_found, 1), value: lastJob.pages_done }),
        lastJob.errors.length ? h("ul", { class: "errors" }, lastJob.errors.slice(0, 8).map((e) => h("li", {}, e))) : null)),
    h("div", { class: "card" }, h("h2", {}, "Add knowledge manually"), h("label", {}, "Upload PDF, Word or text file"), upload, h("label", {}, "Or paste text"), nt, h("div", { style: "margin-top:.5rem" }, nx),
      h("p", {}, h("button", { onclick: async () => { if (await act(() => api("/api/kb/notes", { method: "POST", body: { title: nt.value, text: nx.value } }), "Added")) tenantView(); } }, "Add text"))),
    h("div", { class: "card" }, h("h2", {}, "Business details found"), h("p", { class: "muted" }, "Address, phone, hours and prices the bot answers from. Edit if the crawler got something wrong."), info,
      h("p", {}, h("button", { onclick: () => { let j; try { j = JSON.parse(info.value); } catch (e) { return toast("That isn't valid JSON", true); } act(() => api("/api/kb/info", { method: "PUT", body: { business_info: j } }), "Saved"); } }, "Save details"))));
  if (running) S.timer = setInterval(() => { if (S.tab === "knowledge") tenantView(); else clearInterval(S.timer); }, 4000);
  return wrap;
}

// ------------------------------------------------------------------ FAQs
async function faqs() {
  const list = await api("/api/faqs");
  const drafts = list.filter((f) => f.status === "draft"), pub = list.filter((f) => f.status === "published");
  const q = h("input", { placeholder: "Question" }), a = h("textarea", { placeholder: "Answer" });
  const row = (f) => { const qi = h("input", { value: f.question }), ai = h("textarea", {}); ai.value = f.answer;
    return h("div", { class: "card" }, h("div", { class: "row" }, pill(f.status), f.source_url && h("a", { href: f.source_url, target: "_blank", rel: "noopener" }, "source page")), qi, h("div", { style: "margin-top:.4rem" }, ai),
      h("div", { class: "row", style: "margin-top:.5rem" }, h("button", { onclick: async () => { await act(() => api("/api/faqs/" + f.id, { method: "PATCH", body: { question: qi.value, answer: ai.value } }), "Saved"); } }, "Save"),
        f.status === "draft" ? h("button", { class: "primary", onclick: async () => { await act(() => api("/api/faqs/" + f.id, { method: "PATCH", body: { question: qi.value, answer: ai.value, status: "published" } }), "Published"); tenantView(); } }, "Publish")
          : h("button", { onclick: async () => { await act(() => api("/api/faqs/" + f.id, { method: "PATCH", body: { status: "draft" } }), "Unpublished"); tenantView(); } }, "Unpublish"),
        h("button", { class: "danger", onclick: async () => { await act(() => api("/api/faqs/" + f.id, { method: "DELETE" }), "Deleted"); tenantView(); } }, "Delete"))); };
  return h("div", {}, h("div", { class: "card" }, h("h2", {}, `Review (${drafts.length})`), h("p", { class: "muted" }, "Generated from the website. The bot only uses an FAQ after you publish it."),
    drafts.length ? h("button", { class: "primary", onclick: async () => { await act(() => api("/api/faqs/publish-all", { method: "POST" }), "All published"); tenantView(); } }, "Publish all") : h("p", {}, "Nothing to review.")),
    drafts.map(row), h("div", { class: "card" }, h("h2", {}, "Add a question"), q, h("div", { style: "margin-top:.4rem" }, a), h("p", {}, h("button", { class: "primary", onclick: async () => { if (await act(() => api("/api/faqs", { method: "POST", body: { question: q.value, answer: a.value } }), "Published")) tenantView(); } }, "Add and publish"))),
    h("h2", {}, `Published (${pub.length})`), pub.map(row));
}

// ------------------------------------------------------------------ conversations + leads
async function conversations() {
  const list = await api("/api/conversations"), detail = h("div", { class: "card" }, h("p", { class: "muted" }, "Select a conversation."));
  return h("div", {}, h("div", { class: "card" }, list.length ? h("table", {}, h("thead", {}, h("tr", {}, ["When", "Channel", "First message", "Lead"].map((x) => h("th", {}, x)))), h("tbody", {}, list.map((c) => h("tr", { style: "cursor:pointer", tabindex: 0, onclick: async () => {
    const d = await act(() => api("/api/conversations/" + c.id)); if (!d) return;
    detail.replaceChildren(h("h3", {}, `${d.channel} conversation`), h("div", { class: "chat", "data-lenis-prevent": true }, d.messages.map((m) => h("div", { class: m.role }, m.content))));
  } }, h("td", {}, fmt(c.last_message_at)), h("td", {}, c.channel), h("td", {}, c.preview), h("td", {}, c.has_lead ? pill("ok") : ""))))) : h("p", { class: "muted" }, "No conversations yet.")), detail);
}
async function leads() {
  const list = await api("/api/leads");
  const csv = h("button", { onclick: async () => { const r = await act(() => api("/api/leads.csv", { raw: true })); if (!r) return; const b = await r.blob(); const a = h("a", { href: URL.createObjectURL(b), download: "leads.csv" }); document.body.append(a); a.click(); a.remove(); } }, "Download CSV");
  return h("div", { class: "card" }, h("div", { class: "row" }, h("h2", { class: "grow" }, `Leads (${list.length})`), csv),
    list.length ? h("table", {}, h("thead", {}, h("tr", {}, ["When", "Name", "Phone", "Need", "Source", "Status"].map((x) => h("th", {}, x)))), h("tbody", {}, list.map((l) => {
      const sel = h("select", {}, ["new", "contacted", "won", "lost"].map((s) => h("option", { value: s, selected: s === l.status }, s)));
      sel.addEventListener("change", () => act(() => api("/api/leads/" + l.id, { method: "PATCH", body: { status: sel.value } }), "Updated"));
      return h("tr", {}, h("td", {}, fmt(l.created_at)), h("td", {}, l.name, l.email && h("div", { class: "muted" }, l.email)), h("td", {}, l.phone), h("td", {}, l.need), h("td", {}, l.source), h("td", {}, sel)); }))) : h("p", { class: "muted" }, "Leads appear here when a customer shares their name and phone number."));
}

// ------------------------------------------------------------------ settings
async function settings(t) {
  const f = {}; const field = (key, label, el) => { f[key] = el; return h("div", {}, h("label", {}, label), el); };
  const txt = (k, l, v, type = "text") => field(k, l, h("input", { type, value: v ?? "" }));
  const days = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], hours = {};
  const hoursEls = days.map((d) => { hours[d] = h("input", { value: (t.working_hours || {})[d] || "", placeholder: "06:00-22:00 or closed" }); return h("div", { class: "grow" }, h("label", {}, d.toUpperCase()), hours[d]); });
  const typeSel = field("business_type", "Business type", h("select", {}, ["gym", "clinic", "coaching", "real_estate", "other"].map((x) => h("option", { value: x, selected: x === t.business_type }, x.replace("_", " ")))));
  const chk = (k, l, v) => { f[k] = h("input", { type: "checkbox", checked: v }); return h("label", { class: "inline" }, f[k], h("span", {}, l)); };
  const body = h("div", {}, h("div", { class: "card" }, h("h2", {}, "Bot"), txt("name", "Business name", t.name), typeSel, txt("bot_name", "Bot name", t.bot_name), field("greeting", "Greeting", h("textarea", {}, t.greeting)), txt("tone", "Tone", t.tone), txt("brand_color", "Brand colour (#rrggbb)", t.brand_color), txt("owner_email", "Email for lead alerts", t.owner_email, "email"), txt("allowed_domains", "Websites allowed to show the widget (comma-separated, blank = any)", (t.allowed_domains || []).join(", "))),
    h("div", { class: "card" }, h("h2", {}, "Working hours"), h("p", { class: "muted" }, "24-hour format. Use commas for split shifts: 06:00-11:00,16:00-21:00."), txt("timezone", "Timezone", t.timezone), h("div", { class: "row" }, hoursEls)),
    h("div", { class: "card" }, h("h2", {}, "WhatsApp"), txt("whatsapp_phone_number_id", "Phone number ID (Meta dashboard)", t.whatsapp_phone_number_id), txt("whatsapp_token", t.has_whatsapp_token ? "Access token (saved — type to replace)" : "Access token", "", "password")),
    h("div", { class: "card" }, h("h2", {}, "Crawler"), txt("max_pages", "Max pages (1–100)", t.max_pages, "number"), txt("max_depth", "Max link depth (0–4)", t.max_depth, "number"), chk("crawl_pdfs", "Read linked PDFs (price lists, brochures)", t.crawl_pdfs), chk("auto_rescrape", "Re-scrape weekly", t.auto_rescrape), chk("use_playwright", "Use a headless browser for JavaScript sites (needs a bigger server)", t.use_playwright)));
  const save = h("button", { class: "primary", onclick: async () => {
    const wh = {}; days.forEach((d) => { if (hours[d].value.trim()) wh[d] = hours[d].value.trim(); });
    const p = { name: f.name.value, business_type: f.business_type.value, bot_name: f.bot_name.value, greeting: f.greeting.value, tone: f.tone.value, brand_color: f.brand_color.value, owner_email: f.owner_email.value, timezone: f.timezone.value, working_hours: wh,
      allowed_domains: f.allowed_domains.value.split(",").map((s) => s.trim()).filter(Boolean), whatsapp_phone_number_id: f.whatsapp_phone_number_id.value, max_pages: +f.max_pages.value, max_depth: +f.max_depth.value, crawl_pdfs: f.crawl_pdfs.checked, auto_rescrape: f.auto_rescrape.checked, use_playwright: f.use_playwright.checked };
    if (f.whatsapp_token.value) p.whatsapp_token = f.whatsapp_token.value;
    if (await act(() => api("/api/tenant", { method: "PATCH", body: p }), "Settings saved")) tenantView(); } }, "Save settings");
  body.append(h("p", {}, save));
  if (S.role === "super_admin") body.append(h("div", { class: "card" }, h("h2", {}, "API key"), h("p", { class: "muted" }, "Rotating breaks every website currently using the old key."), h("button", { class: "danger", onclick: async () => { if (confirm("Rotate the API key?")) { await act(() => api(`/api/admin/tenants/${t.id}/rotate-key`, { method: "POST" }), "Key rotated"); tenantView(); } } }, "Rotate key")));
  return body;
}

// ------------------------------------------------------------------ router
function route() {
  if (!S.token) return loginView();
  if (S.role === "super_admin" && !S.tenantId) return tenantsView();
  return tenantView();
}
route();
