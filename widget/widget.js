/*! BizBot chat widget. Embed:
 *  <script src="https://YOUR-WIDGET-HOST/widget.js" data-key="tk_xxx" data-api="https://YOUR-API.onrender.com" defer></script>
 */
(function () {
  "use strict";
  var script = document.currentScript || document.querySelector("script[data-key][src*='widget.js']");
  if (!script || window.__bizbotLoaded) return;
  window.__bizbotLoaded = true;
  var KEY = script.getAttribute("data-key");
  var API = (script.getAttribute("data-api") || window.BIZBOT_API || "").replace(/\/$/, "");
  if (!KEY || !API) { console.error("BizBot: data-key and data-api are required"); return; }

  var STORE = "bizbot:" + KEY;
  var state = load() || { session: rid(), messages: [], open: false };
  var cfg = { bot_name: "Assistant", greeting: "Hi! How can I help?", brand_color: "#0f766e" };
  var ready = false, busy = false;

  function rid() { var a = new Uint8Array(12); (window.crypto || {}).getRandomValues ? crypto.getRandomValues(a) : a.forEach(function (_, i) { a[i] = Math.random() * 256; }); return Array.prototype.map.call(a, function (b) { return ("0" + b.toString(16)).slice(-2); }).join(""); }
  function load() { try { return JSON.parse(localStorage.getItem(STORE)); } catch (e) { return null; } }
  function save() { try { localStorage.setItem(STORE, JSON.stringify({ session: state.session, messages: state.messages.slice(-40), open: state.open })); } catch (e) { } }

  // ---- DOM (inside a shadow root so host-site CSS can't break the widget) ----
  var host = document.createElement("div");
  host.style.cssText = "all:initial;position:fixed;z-index:2147483000;bottom:0;right:0;";
  var root = host.attachShadow ? host.attachShadow({ mode: "open" }) : host;
  root.innerHTML = '<style>' +
    ':host{all:initial}*{box-sizing:border-box;font-family:system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}' +
    '.bubble{position:fixed;right:22px;bottom:22px;width:60px;height:60px;border-radius:50%;border:0;cursor:pointer;color:#fff;background:linear-gradient(135deg,var(--c),color-mix(in srgb,var(--c) 75%,#000));box-shadow:0 10px 30px rgba(0,0,0,.22),0 0 0 1px rgba(255,255,255,.18) inset;display:flex;align-items:center;justify-content:center;transition:transform .28s cubic-bezier(.34,1.56,.64,1),box-shadow .24s ease,opacity .2s ease;z-index:10}' +
    '.bubble:hover{transform:scale(1.08) translateY(-2px);box-shadow:0 14px 38px rgba(0,0,0,.32)}' +
    '.bubble:active{transform:scale(.94)}' +
    '.bubble.is-open{transform:scale(0) rotate(90deg);opacity:0;pointer-events:none}' +
    '.bubble-pulse{position:absolute;width:100%;height:100%;border-radius:50%;background:var(--c);opacity:.4;animation:bubble-glow 2.6s cubic-bezier(0,0,.2,1) infinite;pointer-events:none}' +
    '@keyframes bubble-glow{0%{transform:scale(1);opacity:.45}100%{transform:scale(1.5);opacity:0}}' +
    '.panel{position:fixed;right:22px;bottom:22px;width:380px;max-width:calc(100vw - 28px);height:570px;max-height:calc(100vh - 44px);background:#ffffff;border-radius:24px;box-shadow:0 24px 60px -10px rgba(15,23,42,.28),0 0 0 1px rgba(0,0,0,.06);display:none;flex-direction:column;overflow:hidden;color:#0f172a;transform-origin:bottom right;z-index:20}' +
    '.panel.open{display:flex;animation:panel-pop .32s cubic-bezier(.16,1,.3,1)}' +
    '@keyframes panel-pop{from{opacity:0;transform:scale(.92) translateY(18px)}to{opacity:1;transform:scale(1) translateY(0)}}' +
    '.head{background:linear-gradient(135deg,var(--c),color-mix(in srgb,var(--c) 76%,#020617));color:#fff;padding:16px 18px;display:flex;align-items:center;justify-content:space-between;box-shadow:0 4px 16px rgba(0,0,0,.08);position:relative}' +
    '.head-info{display:flex;align-items:center;gap:12px}' +
    '.avatar{width:38px;height:38px;border-radius:50%;background:rgba(255,255,255,.18);backdrop-filter:blur(8px);display:flex;align-items:center;justify-content:center;box-shadow:0 0 0 1px rgba(255,255,255,.25) inset}' +
    '.head-text{display:flex;flex-direction:column;gap:1px}' +
    '.title{font-weight:700;font-size:15px;letter-spacing:-.015em;line-height:1.2}' +
    '.status{display:flex;align-items:center;gap:6px;font-size:11.5px;opacity:.92;font-weight:500}' +
    '.status-dot{width:7.5px;height:7.5px;border-radius:50%;background:#4ade80;box-shadow:0 0 8px #4ade80;display:inline-block;animation:status-pulse 2s infinite}' +
    '@keyframes status-pulse{0%,100%{opacity:1;transform:scale(1)}50%{opacity:.65;transform:scale(.85)}}' +
    '.head button{background:rgba(255,255,255,.14);border:0;color:#fff;width:30px;height:30px;border-radius:50%;cursor:pointer;display:flex;align-items:center;justify-content:center;transition:all .18s ease}' +
    '.head button:hover{background:rgba(255,255,255,.28);transform:scale(1.1) rotate(90deg)}' +
    '.msgs{flex:1;overflow-y:auto;padding:16px;display:flex;flex-direction:column;gap:12px;background:#f8fafc;scroll-behavior:smooth}' +
    '.msgs::-webkit-scrollbar{width:5px}' +
    '.msgs::-webkit-scrollbar-track{background:transparent}' +
    '.msgs::-webkit-scrollbar-thumb{background:#cbd5e1;border-radius:99px}' +
    '.msgs::-webkit-scrollbar-thumb:hover{background:#94a3b8}' +
    '.m{max-width:85%;padding:11px 15px;border-radius:18px;font-size:14px;line-height:1.55;white-space:pre-wrap;word-wrap:break-word;position:relative;animation:msg-spring .26s cubic-bezier(.16,1,.3,1)}' +
    '@keyframes msg-spring{from{opacity:0;transform:translateY(8px) scale(.98)}to{opacity:1;transform:translateY(0) scale(1)}}' +
    '.m.bot{background:#ffffff;border:1px solid #e2e8f0;color:#0f172a;align-self:flex-start;border-bottom-left-radius:5px;box-shadow:0 2px 8px rgba(0,0,0,.04)}' +
    '.m.me{background:linear-gradient(135deg,var(--c),color-mix(in srgb,var(--c) 82%,#0f172a));color:#ffffff;align-self:flex-end;border-bottom-right-radius:5px;box-shadow:0 3px 12px color-mix(in srgb,var(--c) 25%,transparent)}' +
    '.m a{color:inherit;font-weight:600;text-decoration:none;border-bottom:1.5px solid color-mix(in srgb,currentColor 50%,transparent);transition:border-color .15s;word-break:break-all}' +
    '.m a:hover{border-color:currentColor}' +
    '.src{font-size:11.5px;opacity:.9;margin-top:8px;padding-top:8px;border-top:1px dashed #e2e8f0;display:flex;flex-wrap:wrap;gap:5px;align-items:center}' +
    '.src-pill{background:#f1f5f9;border:1px solid #e2e8f0;padding:3px 9px;border-radius:99px;color:#334155;text-decoration:none!important;font-size:11px;font-weight:500;display:inline-flex;align-items:center;gap:3px;transition:all .15s ease}' +
    '.src-pill:hover{background:#e2e8f0;color:#0f172a;transform:translateY(-1px);box-shadow:0 2px 6px rgba(0,0,0,.06)}' +
    '.note{align-self:center;font-size:12px;color:#475569;background:#f1f5f9;border:1px solid #cbd5e1;border-radius:12px;padding:7px 12px;text-align:center;max-width:92%}' +
    '/* Thinking Orbs Animation */' +
    '.thinking-wrap{display:flex;align-items:center;gap:9px;padding:10px 15px!important;background:#fff;border:1px solid #e2e8f0;border-radius:18px;border-bottom-left-radius:5px;align-self:flex-start;box-shadow:0 2px 8px rgba(0,0,0,.03)}' +
    '.thinking-label{font-size:12.5px;color:#64748b;font-weight:500;letter-spacing:-.01em}' +
    '.orbs-cluster{display:flex;align-items:center;gap:6px;height:18px}' +
    '.thinking-orb{width:8.5px;height:8.5px;border-radius:50%;background:radial-gradient(circle at 35% 35%,#fff,var(--c));box-shadow:0 0 10px var(--c);animation:orb-wave 1.5s ease-in-out infinite}' +
    '.thinking-orb:nth-child(2){animation-delay:.2s;background:radial-gradient(circle at 35% 35%,#fff,color-mix(in srgb,var(--c) 70%,#3b82f6));box-shadow:0 0 10px #3b82f6}' +
    '.thinking-orb:nth-child(3){animation-delay:.4s;background:radial-gradient(circle at 35% 35%,#fff,color-mix(in srgb,var(--c) 60%,#8b5cf6));box-shadow:0 0 10px #8b5cf6}' +
    '@keyframes orb-wave{0%,100%{transform:scale(.75);opacity:.45}50%{transform:scale(1.25);opacity:1}}' +
    '.row{display:flex;gap:8px;padding:12px 14px;border-top:1px solid #f1f5f9;background:#fff;align-items:center}' +
    '.input-wrap{flex:1;position:relative;display:flex;align-items:center;border:1.5px solid #cbd5e1;border-radius:24px;background:#f8fafc;padding:2px 8px;transition:all .18s ease}' +
    '.input-wrap:focus-within{border-color:var(--c);background:#fff;box-shadow:0 0 0 3px color-mix(in srgb,var(--c) 16%,transparent)}' +
    'textarea{width:100%;resize:none;border:0!important;outline:none!important;box-shadow:none!important;-webkit-appearance:none;background:transparent;padding:9px 10px;font-size:14px;max-height:100px;color:#0f172a;line-height:1.4}' +
    'textarea:focus,textarea:focus-visible{outline:none!important;box-shadow:none!important;border:0!important}' +
    '.send{background:linear-gradient(135deg,var(--c),color-mix(in srgb,var(--c) 80%,#000));color:#fff;border:0;border-radius:50%;width:40px;height:40px;display:flex;align-items:center;justify-content:center;cursor:pointer;flex-shrink:0;transition:all .2s cubic-bezier(.34,1.56,.64,1);box-shadow:0 3px 10px color-mix(in srgb,var(--c) 30%,transparent)}' +
    '.send:hover:not(:disabled){transform:scale(1.08) rotate(-6deg);box-shadow:0 5px 16px color-mix(in srgb,var(--c) 45%,transparent)}' +
    '.send:active:not(:disabled){transform:scale(.92)}' +
    '.send:disabled{opacity:.35;cursor:default;box-shadow:none;transform:none}' +
    '.pills-wrap{display:flex;flex-wrap:wrap;gap:7px;margin:4px 0 10px 2px}' +
    '.pill-btn{background:#fff;border:1px solid #cbd5e1;color:#334155;padding:6.5px 13px;border-radius:99px;font-size:12px;font-weight:500;cursor:pointer;transition:all .18s ease;box-shadow:0 1px 4px rgba(0,0,0,.03);display:inline-flex;align-items:center;gap:5px}' +
    '.pill-btn:hover{background:color-mix(in srgb,var(--c) 10%,#fff);border-color:var(--c);color:var(--c);transform:translateY(-1.5px);box-shadow:0 3px 10px rgba(0,0,0,.07)}' +
    '.pill-btn:active{transform:scale(.96)}' +
    '@media(max-width:480px){.panel{right:0;bottom:0;width:100vw;max-width:100vw;height:100dvh;max-height:100dvh;border-radius:0}.bubble{right:16px;bottom:16px}}' +
    '@media(prefers-reduced-motion:reduce){.thinking-orb,.panel.open,.bubble-pulse{animation:none}.bubble{transition:none}}' +
    '</style>' +
    '<button class="bubble" aria-label="Open chat">' +
    '<div class="bubble-pulse" aria-hidden="true"></div>' +
    '<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z"/></svg>' +
    '</button>' +
    '<section class="panel" role="dialog" aria-label="Chat">' +
    '<div class="head">' +
    '<div class="head-info">' +
    '<div class="avatar"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2a4 4 0 0 1 4 4v1a4 4 0 0 1-8 0V6a4 4 0 0 1 4-4z"/><rect x="4" y="11" width="16" height="10" rx="2"/><circle cx="9" cy="16" r="1"/><circle cx="15" cy="16" r="1"/></svg></div>' +
    '<div class="head-text"><span class="title"></span><span class="status"><span class="status-dot"></span>Online</span></div>' +
    '</div>' +
    '<button class="close" aria-label="Close chat"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg></button>' +
    '</div>' +
    '<div class="msgs" aria-live="polite"></div>' +
    '<div class="row">' +
    '<div class="input-wrap"><textarea rows="1" maxlength="1000" placeholder="Type your message…" aria-label="Message"></textarea></div>' +
    '<button class="send" aria-label="Send message"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><line x1="22" y1="2" x2="11" y2="13"></line><polygon points="22 2 15 22 11 13 2 9 22 2"></polygon></svg></button>' +
    '</div>' +
    '</section>';
  var $ = function (s) { return root.querySelector(s); };
  var bubble = $(".bubble"), panel = $(".panel"), msgs = $(".msgs"), input = $("textarea"), sendBtn = $(".send");
  function theme() { host.style.setProperty("--c", cfg.brand_color); root.host && root.host.style.setProperty("--c", cfg.brand_color); $(".title").textContent = cfg.bot_name; }

  function linkify(el, text) {
    var re = /(https?:\/\/[^\s<>"')]+)/g, last = 0, m;
    while ((m = re.exec(text))) {
      el.appendChild(document.createTextNode(text.slice(last, m.index)));
      var a = document.createElement("a"); a.href = m[1]; a.target = "_blank"; a.rel = "noopener noreferrer";
      var display = m[1];
      try {
        var u = new URL(m[1]);
        display = u.hostname + (u.pathname.length > 22 ? u.pathname.slice(0, 18) + "…" : u.pathname);
      } catch (e) {}
      a.textContent = display + " ↗";
      el.appendChild(a); last = m.index + m[1].length;
    }
    el.appendChild(document.createTextNode(text.slice(last)));
  }
  function add(role, text, sources) {
    var d = document.createElement("div"); d.className = "m " + (role === "user" ? "me" : "bot");
    linkify(d, text);
    if (sources && sources.length) {
      var s = document.createElement("div"); s.className = "src"; s.appendChild(document.createTextNode("Sources: "));
      sources.forEach(function (x) {
        var a = document.createElement("a"); a.className = "src-pill"; a.href = x.url; a.target = "_blank"; a.rel = "noopener noreferrer";
        a.textContent = (x.title || x.url).slice(0, 35) + " ↗"; s.appendChild(a);
      });
      d.appendChild(s);
    }
    msgs.appendChild(d); msgs.scrollTop = msgs.scrollHeight; return d;
  }
  function note(text) { var n = document.createElement("div"); n.className = "note"; n.textContent = text; msgs.appendChild(n); msgs.scrollTop = msgs.scrollHeight; return n; }
  function typing() {
    var d = document.createElement("div"); d.className = "thinking-wrap"; d.setAttribute("role", "status"); d.setAttribute("aria-label", "Assistant is thinking");
    var cluster = document.createElement("div"); cluster.className = "orbs-cluster"; cluster.setAttribute("aria-hidden", "true");
    for (var i = 0; i < 3; i++) { var orb = document.createElement("span"); orb.className = "thinking-orb"; cluster.appendChild(orb); }
    d.appendChild(cluster);
    var label = document.createElement("span"); label.className = "thinking-label"; label.textContent = "Thinking…"; d.appendChild(label);
    msgs.appendChild(d); msgs.scrollTop = msgs.scrollHeight; return d;
  }
  var defaultPills = ["🕒 Timings & Hours", "💰 Pricing & Plans", "📍 Location & Contact", "📞 Request a Callback"];
  var customPillsAttr = script.getAttribute("data-starter-pills");
  var starterPills = customPillsAttr ? customPillsAttr.split(",").map(function (s) { return s.trim(); }).filter(Boolean) : defaultPills;

  function renderPills() {
    var existing = msgs.querySelector(".pills-wrap");
    if (existing) existing.remove();
    var wrap = document.createElement("div");
    wrap.className = "pills-wrap";
    starterPills.forEach(function (text) {
      var btn = document.createElement("button");
      btn.className = "pill-btn";
      btn.textContent = text;
      btn.onclick = function () {
        input.value = text.replace(/^[^\w\s]+\s*/, "");
        send();
      };
      wrap.appendChild(btn);
    });
    msgs.appendChild(wrap);
    msgs.scrollTop = msgs.scrollHeight;
  }

  function render() {
    msgs.innerHTML = "";
    if (!state.messages.length) add("bot", cfg.greeting);
    state.messages.forEach(function (m) { add(m.role, m.text, m.sources); });
    if (state.messages.length <= 1) renderPills();
  }

  // ---- network, with free-tier cold start handling ----
  function timeout(ms) { var c = new AbortController(); setTimeout(function () { c.abort(); }, ms); return c.signal; }
  function wake() {
    var n = null, start = Date.now();
    function attempt(resolve) {
      fetch(API + "/api/widget-config?key=" + encodeURIComponent(KEY), { signal: timeout(8000) })
        .then(function (r) { if (r.status === 401 || r.status === 403) throw { fatal: r.status }; if (!r.ok) throw new Error(r.status); return r.json(); })
        .then(function (c) { Object.keys(c).forEach(function (k) { cfg[k] = c[k]; }); ready = true; if (n) n.remove(); theme(); render(); resolve(); })
        .catch(function (e) {
          if (e && e.fatal) { if (n) n.remove(); note(e.fatal === 403 ? "This chat isn't enabled for this website." : "Chat is unavailable."); return; }
          if (Date.now() - start > 90000) { if (n) n.remove(); note("We couldn't reach the assistant. Please try again later."); return; }
          if (!n) n = note("Waking up the assistant… this can take up to a minute the first time.");
          setTimeout(function () { attempt(resolve); }, 2500);
        });
    }
    return new Promise(attempt);
  }
  var wakePromise = null;
  function ensureReady() { if (ready) return Promise.resolve(); return wakePromise || (wakePromise = wake()); }

  function send() {
    var text = input.value.trim();
    if (!text || busy) return;
    var pw = msgs.querySelector(".pills-wrap");
    if (pw) pw.remove();
    input.value = ""; busy = true; sendBtn.disabled = true;
    state.messages.push({ role: "user", text: text }); add("user", text); save();
    var t = typing(), slow = setTimeout(function () { t.remove(); t = note("Still working on it… the server is waking up."); }, 7000);
    ensureReady().then(function () {
      return fetch(API + "/api/chat", { method: "POST", headers: { "Content-Type": "application/json", "X-API-Key": KEY }, body: JSON.stringify({ message: text, session_id: state.session }), signal: timeout(60000) });
    }).then(function (r) {
      if (r.status === 429) throw { msg: "You're sending messages too fast. Please wait a moment." };
      if (!r.ok) throw { msg: "Sorry, something went wrong. Please try again." };
      return r.json();
    }).then(function (d) {
      clearTimeout(slow); t.remove(); state.messages.push({ role: "bot", text: d.reply, sources: d.sources }); add("bot", d.reply, d.sources);
    }).catch(function (e) {
      clearTimeout(slow); t.remove(); note((e && e.msg) || "Connection problem. Please try again.");
    }).then(function () { busy = false; sendBtn.disabled = false; save(); input.focus(); });
  }

  function toggle(open) {
    state.open = open;
    panel.classList.toggle("open", open);
    bubble.classList.toggle("is-open", open);
    save();
    if (open) { ensureReady(); setTimeout(function () { input.focus(); }, 60); }
  }
  bubble.addEventListener("click", function () { toggle(true); });
  $(".close").addEventListener("click", function () { toggle(false); });
  sendBtn.addEventListener("click", send);
  input.addEventListener("keydown", function (e) { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } if (e.key === "Escape") toggle(false); });

  // Expose global client SDK so the website can control and trigger the chatbot
  window.BizBot = {
    open: function () { toggle(true); },
    close: function () { toggle(false); },
    toggle: function () { toggle(!state.open); },
    ask: function (question) {
      if (!question) return;
      toggle(true);
      input.value = question;
      send();
    }
  };

  function mount() { document.body.appendChild(host); theme(); render(); if (state.open) toggle(true); else ensureReady(); /* pre-warm the server */ }
  if (document.body) mount(); else document.addEventListener("DOMContentLoaded", mount);
})();
