"use strict";
const API = (window.BIZBOT_API || "").replace(/\/$/, "");
const S = { token: sessionStorage.getItem("bb_token"), role: sessionStorage.getItem("bb_role"), email: sessionStorage.getItem("bb_email"),
            ownTenant: sessionStorage.getItem("bb_tenant"), tenantId: sessionStorage.getItem("bb_pick"), tab: "overview", timer: null };
const $app = document.getElementById("app");
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function animateView(includeSide = false) {
  if (!window.gsap || reducedMotion) return;
  const sel = includeSide ? ".side, main > h1, main > .grid, main > .card, main > div > .card, .login-wrap > .card"
                          : "main > h1, main > .grid, main > .card, main > div > .card, .login-wrap > .card";
  const targets = $app.querySelectorAll(sel);
  if (targets.length) window.gsap.from(targets, { y: 12, opacity: 0, duration: 0.34, ease: "power2.out", stagger: 0.04, clearProps: "transform,opacity" });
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
  const visitorLogin = h("button", {
    type: "button",
    onclick: () => {
      email.value = "demo@gmail.com";
      pw.value = "admin@123";
      form.requestSubmit();
    }
  }, "Sign in as Hackathon Visitor →");
  const demoCard = h("div", { class: "card login-demo" },
    h("h2", {}, "Hackathon Visitor & Live Demo"),
    h("p", { class: "muted" }, "Read-only reviewer login to inspect the knowledge base & run live extraction previews (no DB changes, no widget embed key):"),
    h("pre", {}, "Email:    demo@gmail.com\nPassword: admin@123"),
    h("div", { class: "row" },
      visitorLogin,
      h("a", { class: "btn-link", href: "/demo.html" }, "Open Live Sample Site →")));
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
  const usersList = h("div", { style: "margin-top:.8rem" });
  const name = h("input", { placeholder: "Business name", required: true }), type = h("select", {}, ["gym", "clinic", "coaching", "real_estate", "other"].map((t) => h("option", { value: t }, t.replace("_", " "))));
  const owner = h("input", { type: "email", placeholder: "Owner email (lead alerts)" }), aem = h("input", { type: "email", placeholder: "Client login email" }), apw = h("input", { type: "text", placeholder: "Client login password (8+ chars)" });
  const create = h("form", { class: "card", onsubmit: async (ev) => {
    ev.preventDefault();
    const r = await act(() => api("/api/admin/tenants", { method: "POST", body: { name: name.value, business_type: type.value, owner_email: owner.value, admin_email: aem.value || null, admin_password: apw.value || null } }), "Client created");
    if (r) tenantsView();
  } }, h("h2", {}, "Add a client"), h("div", { class: "row" }, h("div", { class: "grow" }, name), h("div", {}, type)), h("div", { class: "row", style: "margin-top:.5rem" }, h("div", { class: "grow" }, owner), h("div", { class: "grow" }, aem), h("div", { class: "grow" }, apw)), h("p", {}, h("button", { class: "primary" }, "Create client")));

  const uTenant = h("select", {});
  const uRole = h("select", {}, [
    h("option", { value: "reviewer" }, "Hackathon Reviewer (read-only + extraction preview, no widget key)"),
    h("option", { value: "tenant_admin" }, "Client Admin (full edit for that tenant)")
  ]);
  const uEmail = h("input", { type: "email", placeholder: "Team/judge email", required: true });
  const uPass = h("input", { type: "text", placeholder: "Password (8+ chars)", required: true });
  const createUser = h("form", { class: "card", onsubmit: async (ev) => {
    ev.preventDefault();
    const r = await act(() => api("/api/admin/users", { method: "POST", body: { tenant_id: uTenant.value, email: uEmail.value, password: uPass.value, role: uRole.value } }), "Login created");
    if (r) tenantsView();
  } }, h("h2", {}, "Team & Reviewer Logins"),
    h("p", { class: "muted" }, "Create a non-superadmin login so hackathon judges or team members can inspect the knowledge base and run extraction previews without editing the database or seeing the widget embed key."),
    h("div", { class: "row" }, h("div", { class: "grow" }, uTenant), h("div", { class: "grow" }, uRole)),
    h("div", { class: "row", style: "margin-top:.5rem" }, h("div", { class: "grow" }, uEmail), h("div", { class: "grow" }, uPass)),
    h("p", {}, h("button", { class: "primary" }, "Create login")),
    usersList);

  wrap.append(create, h("div", { class: "card" }, h("h2", {}, "All clients"), list), createUser);
  $app.replaceChildren(shell(wrap, true));
  animateView();
  const [tenants, users] = await Promise.all([act(() => api("/api/admin/tenants")), act(() => api("/api/admin/users"))]);
  const tList = tenants || [];
  const tMap = Object.fromEntries(tList.map((t) => [t.id, t.name]));
  uTenant.replaceChildren(...tList.map((t) => h("option", { value: t.id }, `${t.name} (${t.slug})`)));
  list.replaceChildren(tList.length ? h("table", {}, h("thead", {}, h("tr", {}, ["Name", "Type", "Last crawled", ""].map((x) => h("th", {}, x)))), h("tbody", {}, tList.map((t) => h("tr", {},
    h("td", {}, t.name, h("div", { class: "muted" }, t.slug)), h("td", {}, t.business_type), h("td", {}, fmt(t.last_crawled_at)),
    h("td", {}, h("button", { onclick: () => { S.tenantId = t.id; sessionStorage.setItem("bb_pick", t.id); S.tab = "overview"; route(); } }, "Open"), " ",
      h("button", { class: "danger", onclick: async () => { if (confirm(`Delete ${t.name} and all its data?`)) { await act(() => api("/api/admin/tenants/" + t.id, { method: "DELETE" }), "Deleted"); tenantsView(); } } }, "Delete")))))) : h("p", { class: "muted" }, "No clients yet. Add your first one above."));
  const uList = users || [];
  usersList.replaceChildren(uList.length ? h("table", {}, h("thead", {}, h("tr", {}, ["Email", "Role", "Client", ""].map((x) => h("th", {}, x)))), h("tbody", {}, uList.map((u) => h("tr", {},
    h("td", {}, u.email), h("td", {}, pill(u.role === "reviewer" ? "ok" : "new"), " ", u.role), h("td", {}, tMap[u.tenant_id] || u.tenant_id || "—"),
    h("td", {}, h("button", { class: "danger", onclick: async () => { if (confirm(`Remove login ${u.email}?`)) { await act(() => api("/api/admin/users/" + u.id, { method: "DELETE" }), "Removed"); tenantsView(); } } }, "Remove")))))) : h("p", { class: "muted" }, "No team or reviewer logins yet."));
}

// ------------------------------------------------------------------ shell
const isReviewer = () => S.role === "reviewer";
const TABS = [["overview", "Overview"], ["knowledge", "Knowledge"], ["faqs", "FAQs"], ["conversations", "Conversations"], ["leads", "Leads"], ["settings", "Settings"]];
function shell(content, tenantsPage) {
  const roleLabel = isReviewer() ? " · reviewer (read-only)" : (S.role === "super_admin" ? " · super admin" : "");
  const nav = h("nav", { class: "side", "aria-label": "Dashboard navigation" },
    h("div", { class: "brand" }, "BizBot"),
    h("div", { class: "who" }, S.email + roleLabel));
  if (S.role === "super_admin") nav.append(h("button", { "aria-current": tenantsPage ? "page" : null, onclick: () => { S.tenantId = null; sessionStorage.removeItem("bb_pick"); route(); } }, "All clients"));
  if (!tenantsPage) TABS.forEach(([k, label]) => nav.append(h("button", { "aria-current": S.tab === k ? "page" : null, onclick: () => { S.tab = k; window.scrollTo({ top: 0, behavior: "instant" }); route(); } }, label)));
  nav.append(h("div", { class: "side-foot" },
    h("a", { class: "side-link", href: "/demo.html", target: "_blank", rel: "noopener" }, "Live Sample Site ↗"),
    h("button", { onclick: logout }, "Sign out")));
  return h("div", { class: "shell" }, nav, content);
}

async function tenantView() {
  clearInterval(S.timer);
  const existingShell = $app.querySelector(".shell");
  const body = h("main", {}, h("p", { class: "muted" }, "Loading…"));
  $app.replaceChildren(shell(body));
  if (!existingShell) animateView(true);
  const t = await act(() => api("/api/tenant"));
  if (!t) return;
  const views = { overview, knowledge, faqs, conversations, leads, settings };
  body.replaceChildren(h("h1", {}, t.name), await views[S.tab](t));
  animateView(false);
}

// ------------------------------------------------------------------ overview
async function overview(t) {
  const s = await api("/api/stats"), kb = await api("/api/kb");
  const widgetUrl = window.BIZBOT_WIDGET_URL || location.origin + "/widget.js";
  const apiBase = API || location.origin;
  const statsGrid = h("div", { class: "grid" }, [["Conversations (7 days)", s.conversations_7d], ["Messages (7 days)", s.messages_7d], ["Leads (7 days)", s.leads_7d], ["Leads total", s.leads_total], ["Messages today", `${s.messages_24h} / ${s.daily_cap}`], ["Knowledge chunks", kb.chunks]].map(([l, v]) => h("div", { class: "stat" }, h("b", {}, v), l)));
  if (isReviewer() || !t.api_key) {
    return h("div", {}, statsGrid,
      h("div", { class: "card", style: "margin-top:1.1rem" }, h("h2", {}, "Reviewer access (read-only)"),
        h("p", { class: "muted" }, "You can inspect the knowledge base, FAQs, conversations, leads, and run live extraction previews on the Knowledge tab. The widget embed script and tenant API key are hidden for reviewer accounts."),
        h("a", { class: "btn-link", href: "/demo.html", target: "_blank", rel: "noopener" }, "Open Live Sample Site →")));
  }
  const snippet = `<script src="${widgetUrl}" data-key="${t.api_key}" data-api="${apiBase}" defer></` + `script>`;
  const demoHref = `/demo.html?key=${encodeURIComponent(t.api_key)}&api=${encodeURIComponent(apiBase)}&name=${encodeURIComponent(t.name)}`;
  return h("div", {}, statsGrid,
    h("div", { class: "card", style: "margin-top:1.1rem" }, h("h2", {}, "Add the chatbot to any website"), h("p", { class: "muted" }, "This framework-independent script works on HTML sites, CMS platforms, and React or other web apps. Add it to the site-wide footer or root layout wherever custom scripts are allowed."), h("pre", {}, snippet),
      h("div", { class: "row" },
        h("button", { onclick: () => navigator.clipboard.writeText(snippet).then(() => toast("Copied")) }, "Copy snippet"),
        h("a", { class: "btn-link", href: demoHref, target: "_blank", rel: "noopener" }, "Test on Live Sample Site →"))),
    h("div", { class: "card" }, h("h2", {}, "WhatsApp"), h("p", {}, "Webhook URL: ", h("code", {}, apiBase + "/webhooks/whatsapp")), h("p", { class: "muted" }, t.whatsapp_phone_number_id ? "Connected to phone number ID " + t.whatsapp_phone_number_id : "Not connected. Add the phone number ID and token in Settings.")));
}

// ------------------------------------------------------------------ knowledge
async function knowledge(t) {
  const ro = isReviewer();
  const wrap = h("div", {});
  const [sources, jobs, kb, chunks] = await Promise.all([api("/api/sources"), api("/api/crawl/jobs"), api("/api/kb"), api("/api/kb/chunks")]);
  const running = jobs.some((j) => ["queued", "running"].includes(j.status));

  // Stateless extraction sandbox (available to reviewers and admins; never alters DB)
  const previewUrl = h("input", { type: "url", placeholder: "https://example.com/menu", value: location.origin + "/demo.html", required: true });
  const previewOut = h("div", { style: "margin-top:.8rem" });
  const previewBtn = h("button", { class: "primary", type: "submit" }, "Run extraction preview");
  const previewCard = h("div", { class: "card" },
    h("h2", {}, "Try live extraction (no database changes)"),
    h("p", { class: "muted" }, "Test the SSRF-guarded crawler, HTML/table/JSON-LD extractor, and chunker on any public URL without modifying the knowledge base."),
    h("form", { class: "row", onsubmit: async (ev) => {
      ev.preventDefault();
      previewBtn.disabled = true;
      previewOut.replaceChildren(h("p", { class: "muted" }, "Fetching and extracting…"));
      const res = await act(() => api("/api/extract-preview", { method: "POST", body: { url: previewUrl.value } }));
      previewBtn.disabled = false;
      if (!res) { previewOut.replaceChildren(); return; }
      previewOut.replaceChildren(
        h("p", {}, pill("ok"), ` ${res.title || res.url} · ${res.chunks_count} chunks extracted (not saved to DB)`),
        h("label", {}, "Extracted business details (JSON-LD / regex)"),
        h("pre", {}, JSON.stringify(res.business_info || {}, null, 2)),
        h("label", {}, `Extracted chunks preview (${res.chunks.length} shown)`),
        res.chunks.map((c) => h("pre", {}, (c.heading ? `[${c.heading}]\n` : "") + c.content)));
    } },
      h("div", { class: "grow" }, previewUrl),
      previewBtn,
      h("button", { type: "button", onclick: () => { previewUrl.value = location.origin + "/demo.html"; } }, "Sample site")),
    previewOut);

  const info = h("textarea", { style: "min-height:160px", class: "mono", disabled: ro }); info.value = JSON.stringify(kb.business_info || {}, null, 2);
  const lastJob = jobs[0];

  if (ro) {
    const chunkSearch = h("input", { type: "search", placeholder: "Search indexed knowledge chunks (e.g. Jain, Banquet, FC Road)…", style: "margin-bottom:.8rem" });
    const chunkList = h("div", { class: "chunk-list", "data-lenis-prevent": true });
    const renderChunks = (q) => {
      const needle = (q || "").trim().toLowerCase();
      const filtered = needle ? chunks.filter((c) => (c.content + " " + (c.heading || "") + " " + (c.page_title || "")).toLowerCase().includes(needle)) : chunks;
      chunkList.replaceChildren(filtered.length
        ? filtered.map((c) => h("div", { class: "chunk-item" },
            h("div", { class: "chunk-head" }, pill(c.kind === "faq" ? "ok" : "new"), h("span", {}, c.heading || c.page_title || c.source_url)),
            h("p", { class: "chunk-body" }, c.content)))
        : h("p", { class: "muted" }, chunks.length ? "No chunks match that search." : "No chunks indexed yet."));
    };
    chunkSearch.addEventListener("input", () => renderChunks(chunkSearch.value));
    renderChunks("");

    const bi = kb.business_info || {};
    const biKeys = Object.entries(bi).filter(([, v]) => v != null && (!Array.isArray(v) || v.length) && (typeof v !== "object" || Object.keys(v).length));
    const biNode = biKeys.length
      ? h("div", { class: "kv-grid" }, biKeys.map(([k, v]) => h("div", { class: "kv-box" },
          h("b", {}, k.replace(/_/g, " ")),
          h("div", { class: "chunk-body" }, Array.isArray(v) ? v.map((x) => typeof x === "object" ? `${x.name || ""}${x.price ? " (" + x.price + ")" : ""}` : String(x)).join(", ") : (typeof v === "object" ? JSON.stringify(v) : String(v))))))
      : h("p", { class: "muted" }, "No structured business details saved yet — run extraction preview above to inspect a page.");

    wrap.append(
      previewCard,
      h("div", { class: "card" }, h("h2", {}, "Sources (read-only)"),
        sources.length ? h("table", {}, h("thead", {}, h("tr", {}, ["Source", "Status", "Chunks"].map((x) => h("th", {}, x)))), h("tbody", {}, sources.map((s) => h("tr", {}, h("td", {}, s.name || s.url, h("div", { class: "muted" }, s.type)), h("td", {}, pill(s.status)), h("td", {}, s.chunks))))) : h("p", { class: "muted" }, "No sources yet.")),
      h("div", { class: "card" }, h("h2", {}, `Knowledge chunks (${kb.chunks})`), chunkSearch, chunkList),
      h("div", { class: "card" }, h("h2", {}, "Business details found"), biNode));
    return wrap;
  }

  const consent = h("input", { type: "checkbox", checked: t.consent_scraping });
  consent.addEventListener("change", () => act(() => api("/api/tenant", { method: "PATCH", body: { consent_scraping: consent.checked } }), consent.checked ? "Consent recorded" : "Consent removed"));
  const url = h("input", { type: "url", placeholder: "https://clientwebsite.com", required: true }), stype = h("select", {}, [["website", "Website (crawl)"], ["page", "Single page"], ["gsheet", "Google Sheet (public)"], ["gdoc", "Google Doc (public)"]].map(([v, l]) => h("option", { value: v }, l)));
  const build = h("button", { class: "primary", disabled: running || !sources.length }, running ? "Crawling…" : (kb.chunks ? "Re-scrape now" : "Build knowledge base"));
  build.onclick = async () => { if (await act(() => api("/api/crawl", { method: "POST" }), "Crawl started")) tenantView(); };
  const upload = h("input", { type: "file", accept: ".pdf,.docx,.txt,.md" });
  upload.addEventListener("change", async () => { const f = new FormData(); f.append("file", upload.files[0]); if (await act(() => api("/api/sources/upload", { method: "POST", form: f }), "File added")) tenantView(); });
  const nt = h("input", { placeholder: "Title, e.g. Refund policy" }), nx = h("textarea", { placeholder: "Paste any text the bot should know" });
  wrap.append(
    h("div", { class: "card" }, h("h2", {}, "Sources"), h("label", { class: "inline" }, consent, h("span", {}, "I own this website or have the owner's permission to scrape it. The crawler also obeys robots.txt.")),
      sources.length ? h("table", {}, h("thead", {}, h("tr", {}, ["Source", "Status", "Chunks", ""].map((x) => h("th", {}, x)))), h("tbody", {}, sources.map((s) => h("tr", {}, h("td", {}, s.name || s.url, h("div", { class: "muted" }, s.type), s.last_error && h("div", { class: "muted" }, s.last_error)), h("td", {}, pill(s.status)), h("td", {}, s.chunks), h("td", {}, h("button", { class: "danger", onclick: async () => { if (confirm("Remove this source and its knowledge?")) { await act(() => api("/api/sources/" + s.id, { method: "DELETE" })); tenantView(); } } }, "Remove")))))) : h("p", { class: "muted" }, "Add the client's website to get started."),
      h("form", { class: "row", style: "margin-top:.8rem", onsubmit: async (ev) => { ev.preventDefault(); if (await act(() => api("/api/sources", { method: "POST", body: { type: stype.value, url: url.value } }), "Source added")) tenantView(); } }, h("div", {}, stype), h("div", { class: "grow" }, url), h("button", { type: "submit" }, "Add source"),
        h("button", { type: "button", onclick: () => { stype.value = "page"; url.value = location.origin + "/demo.html"; toast("Sample site URL filled — click Add source"); } }, "Use sample site"))),
    h("div", { class: "card" }, h("h2", {}, "Build"), h("p", { class: "muted" }, `${kb.pages} pages · ${kb.chunks} chunks · last updated ${fmt(kb.last_crawled_at)}. Re-crawls run weekly automatically if enabled.`), build,
      lastJob && h("div", { style: "margin-top:.9rem" }, h("div", {}, pill(lastJob.status), " ", `${lastJob.pages_done}/${lastJob.pages_found || "?"} pages · +${lastJob.chunks_added} new · ${lastJob.chunks_reused} unchanged · ${lastJob.chunks_removed} removed · ${lastJob.faqs_generated} FAQ drafts`),
        running && h("progress", { max: Math.max(lastJob.pages_found, 1), value: lastJob.pages_done }),
        lastJob.errors.length ? h("ul", { class: "errors" }, lastJob.errors.slice(0, 8).map((e) => h("li", {}, e))) : null)),
    previewCard,
    h("div", { class: "card" }, h("h2", {}, "Add knowledge manually"), h("label", {}, "Upload PDF, Word or text file"), upload, h("label", {}, "Or paste text"), nt, h("div", { style: "margin-top:.5rem" }, nx),
      h("p", {}, h("button", { onclick: async () => { if (await act(() => api("/api/kb/notes", { method: "POST", body: { title: nt.value, text: nx.value } }), "Added")) tenantView(); } }, "Add text"))),
    h("div", { class: "card" }, h("h2", {}, "Business details found"), h("p", { class: "muted" }, "Address, phone, hours and prices the bot answers from. Edit if the crawler got something wrong."), info,
      h("p", {}, h("button", { onclick: () => { let j; try { j = JSON.parse(info.value); } catch (e) { return toast("That isn't valid JSON", true); } act(() => api("/api/kb/info", { method: "PUT", body: { business_info: j } }), "Saved"); } }, "Save details"))));
  if (running) S.timer = setInterval(() => { if (S.tab === "knowledge") tenantView(); else clearInterval(S.timer); }, 4000);
  return wrap;
}

// ------------------------------------------------------------------ FAQs
async function faqs() {
  const ro = isReviewer();
  const list = await api("/api/faqs");
  const drafts = list.filter((f) => f.status === "draft"), pub = list.filter((f) => f.status === "published");
  const q = h("input", { placeholder: "Question" }), a = h("textarea", { placeholder: "Answer" });
  const row = (f) => { const qi = h("input", { value: f.question, disabled: ro }), ai = h("textarea", { disabled: ro }); ai.value = f.answer;
    return h("div", { class: "card" }, h("div", { class: "row" }, pill(f.status), f.source_url && h("a", { href: f.source_url, target: "_blank", rel: "noopener" }, "source page")), qi, h("div", { style: "margin-top:.4rem" }, ai),
      !ro && h("div", { class: "row", style: "margin-top:.5rem" }, h("button", { onclick: async () => { await act(() => api("/api/faqs/" + f.id, { method: "PATCH", body: { question: qi.value, answer: ai.value } }), "Saved"); } }, "Save"),
        f.status === "draft" ? h("button", { class: "primary", onclick: async () => { await act(() => api("/api/faqs/" + f.id, { method: "PATCH", body: { question: qi.value, answer: ai.value, status: "published" } }), "Published"); tenantView(); } }, "Publish")
          : h("button", { onclick: async () => { await act(() => api("/api/faqs/" + f.id, { method: "PATCH", body: { status: "draft" } }), "Unpublished"); tenantView(); } }, "Unpublish"),
        h("button", { class: "danger", onclick: async () => { await act(() => api("/api/faqs/" + f.id, { method: "DELETE" }), "Deleted"); tenantView(); } }, "Delete"))); };
  return h("div", {}, h("div", { class: "card" }, h("h2", {}, `Review (${drafts.length})`), h("p", { class: "muted" }, "Generated from the website. The bot only uses an FAQ after you publish it."),
    !ro && (drafts.length ? h("button", { class: "primary", onclick: async () => { await act(() => api("/api/faqs/publish-all", { method: "POST" }), "All published"); tenantView(); } }, "Publish all") : h("p", {}, "Nothing to review."))),
    drafts.map(row),
    !ro && h("div", { class: "card" }, h("h2", {}, "Add a question"), q, h("div", { style: "margin-top:.4rem" }, a), h("p", {}, h("button", { class: "primary", onclick: async () => { if (await act(() => api("/api/faqs", { method: "POST", body: { question: q.value, answer: a.value } }), "Published")) tenantView(); } }, "Add and publish"))),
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
  const ro = isReviewer();
  const list = await api("/api/leads");
  const csv = h("button", { onclick: async () => { const r = await act(() => api("/api/leads.csv", { raw: true })); if (!r) return; const b = await r.blob(); const a = h("a", { href: URL.createObjectURL(b), download: "leads.csv" }); document.body.append(a); a.click(); a.remove(); } }, "Download CSV");
  return h("div", { class: "card" }, h("div", { class: "row" }, h("h2", { class: "grow" }, `Leads (${list.length})`), !ro && csv),
    list.length ? h("table", {}, h("thead", {}, h("tr", {}, ["When", "Name", "Phone", "Need", "Source", "Status"].map((x) => h("th", {}, x)))), h("tbody", {}, list.map((l) => {
      let statusCell;
      if (ro) { statusCell = pill(l.status); }
      else {
        const sel = h("select", {}, ["new", "contacted", "won", "lost"].map((s) => h("option", { value: s, selected: s === l.status }, s)));
        sel.addEventListener("change", () => act(() => api("/api/leads/" + l.id, { method: "PATCH", body: { status: sel.value } }), "Updated"));
        statusCell = sel;
      }
      return h("tr", {}, h("td", {}, fmt(l.created_at)), h("td", {}, l.name, l.email && h("div", { class: "muted" }, l.email)), h("td", {}, l.phone), h("td", {}, l.need), h("td", {}, l.source), h("td", {}, statusCell)); }))) : h("p", { class: "muted" }, "Leads appear here when a customer shares their name and phone number."));
}

// ------------------------------------------------------------------ settings
async function settings(t) {
  const ro = isReviewer();
  const f = {}; const field = (key, label, el) => { f[key] = el; return h("div", {}, h("label", {}, label), el); };
  const txt = (k, l, v, type = "text") => field(k, l, h("input", { type, value: v ?? "", disabled: ro }));
  const days = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], hours = {};
  const hoursEls = days.map((d) => { hours[d] = h("input", { value: (t.working_hours || {})[d] || "", placeholder: "06:00-22:00 or closed", disabled: ro }); return h("div", { class: "grow" }, h("label", {}, d.toUpperCase()), hours[d]); });
  const typeSel = field("business_type", "Business type", h("select", { disabled: ro }, ["gym", "clinic", "coaching", "real_estate", "other"].map((x) => h("option", { value: x, selected: x === t.business_type }, x.replace("_", " ")))));
  const chk = (k, l, v) => { f[k] = h("input", { type: "checkbox", checked: v, disabled: ro }); return h("label", { class: "inline" }, f[k], h("span", {}, l)); };
  const body = h("div", {}, h("div", { class: "card" }, h("h2", {}, "Bot"), txt("name", "Business name", t.name), typeSel, txt("bot_name", "Bot name", t.bot_name), field("greeting", "Greeting", h("textarea", { disabled: ro }, t.greeting)), txt("tone", "Tone", t.tone), txt("brand_color", "Brand colour (#rrggbb)", t.brand_color), !ro && txt("owner_email", "Email for lead alerts", t.owner_email, "email"), txt("allowed_domains", "Websites allowed to show the widget (comma-separated, blank = any)", (t.allowed_domains || []).join(", "))),
    h("div", { class: "card" }, h("h2", {}, "Working hours"), h("p", { class: "muted" }, "24-hour format. Use commas for split shifts: 06:00-11:00,16:00-21:00."), txt("timezone", "Timezone", t.timezone), h("div", { class: "row" }, hoursEls)),
    !ro && h("div", { class: "card" }, h("h2", {}, "WhatsApp"), txt("whatsapp_phone_number_id", "Phone number ID (Meta dashboard)", t.whatsapp_phone_number_id), txt("whatsapp_token", t.has_whatsapp_token ? "Access token (saved — type to replace)" : "Access token", "", "password")),
    h("div", { class: "card" }, h("h2", {}, "Crawler"), txt("max_pages", "Max pages (1–100)", t.max_pages, "number"), txt("max_depth", "Max link depth (0–4)", t.max_depth, "number"), chk("crawl_pdfs", "Read linked PDFs (price lists, brochures)", t.crawl_pdfs), chk("auto_rescrape", "Re-scrape weekly", t.auto_rescrape), chk("use_playwright", "Use a headless browser for JavaScript sites (needs a bigger server)", t.use_playwright)));
  if (!ro) {
    const save = h("button", { class: "primary", onclick: async () => {
      const wh = {}; days.forEach((d) => { if (hours[d].value.trim()) wh[d] = hours[d].value.trim(); });
      const p = { name: f.name.value, business_type: f.business_type.value, bot_name: f.bot_name.value, greeting: f.greeting.value, tone: f.tone.value, brand_color: f.brand_color.value, owner_email: f.owner_email.value, timezone: f.timezone.value, working_hours: wh,
        allowed_domains: f.allowed_domains.value.split(",").map((s) => s.trim()).filter(Boolean), whatsapp_phone_number_id: f.whatsapp_phone_number_id.value, max_pages: +f.max_pages.value, max_depth: +f.max_depth.value, crawl_pdfs: f.crawl_pdfs.checked, auto_rescrape: f.auto_rescrape.checked, use_playwright: f.use_playwright.checked };
      if (f.whatsapp_token.value) p.whatsapp_token = f.whatsapp_token.value;
      if (await act(() => api("/api/tenant", { method: "PATCH", body: p }), "Settings saved")) tenantView(); } }, "Save settings");
    body.append(h("p", {}, save));
  }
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
