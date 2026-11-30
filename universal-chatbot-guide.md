# Universal AI Chatbot Platform — Complete Guide

> **What you already have**: A production-ready, multi-tenant chatbot platform (`chatbot-platform/`) that crawls *any website*, builds a vector knowledge base from it, and serves a one-line embeddable widget. 100% free-tier deployable.

---

## Architecture Overview

```mermaid
flowchart LR
    A["Any Website\n(your-client.com)"] -->|"&lt;script&gt; tag"| W["widget.js\n(CDN — Cloudflare Pages / Netlify)"]
    W -->|"POST /api/chat + API key"| B["FastAPI Backend\n(Render free tier)"]
    B -->|"embed query"| G["Gemini API\n(free — no card needed)"]
    B -->|"vector search"| DB["Neon Postgres\n+ pgvector (free)"]
    DB -->|"top-6 chunks"| B
    G -->|"grounded answer"| B
    B --> W
    Admin["Your Dashboard\n(dashboard/index.html)"] -->|"JWT"| B
    Admin -->|"trigger crawl"| Crawler["Crawler\n(same FastAPI process)"]
    Crawler -->|"scrapes"| A
    Crawler -->|"embed + store"| DB
```

---

## How It Works — End to End

1. **You add a website URL** in the dashboard → tick "I have permission" → click **Build knowledge base**
2. The backend crawler **visits every page** (robots.txt-aware, sitemap-first, rate-limited) and extracts clean text
3. Text is split into ~500-token **chunks** with section headings, embedded via Gemini, stored as **vectors in Postgres**
4. When a visitor sends a message → query is embedded → **cosine similarity search** finds the top 6 matching chunks → Gemini generates a **grounded answer** from only those chunks
5. If no good match → bot says so and **captures their name + phone** as a lead (emailed to you)

---

## Free Services Stack

| Service | What it does | Free limits |
|---|---|---|
| **Gemini API** (Google AI Studio) | Chat answers + embeddings | ~250 chats/day across all bots |
| **Neon** (neon.tech) | Postgres + pgvector DB | 0.5 GB, 100+ clients |
| **Render** (render.com) | Hosts the FastAPI backend | 750 hrs/month (sleeps after 15 min idle) |
| **Cloudflare Pages** or **Netlify** | Hosts widget.js + dashboard | Unlimited requests, forever free |
| **GitHub Actions** | Weekly re-crawl cron | 2,000 min/month free |
| **UptimeRobot** | Keeps Render warm (pings every 5 min) | Free |
| **Gmail App Password** | Lead alert emails | Free |

> [!IMPORTANT]
> **Gemini API key**: Go to https://aistudio.google.com/apikey → **Create API key** — just a Google account, no credit card needed.

---

## Step-by-Step Setup

### Step 1 — Get a Gemini API key (2 min)

1. Go to **https://aistudio.google.com/apikey**
2. Sign in with any Google account
3. Click **Create API key** → copy it

---

### Step 2 — Set up the Free Database (5 min)

1. Sign up at **https://neon.tech** (free, no card)
2. Create a new project → choose a region close to you
3. Go to **Dashboard → Connect → enable Connection pooling**
4. Copy the connection string — it looks like:
   ```
   postgresql://user:pass@ep-xxx-pooler.region.aws.neon.tech/neondb?sslmode=require
   ```

---

### Step 3 — Deploy the Backend on Render (10 min)

1. Push your `chatbot-platform/` folder to a GitHub repo
2. Go to **https://render.com** → **New → Blueprint** → connect GitHub → select the repo (it reads `render.yaml` automatically)
3. Set these environment variables when prompted:

   | Variable | Value |
   |---|---|
   | `DATABASE_URL` | Your Neon connection string |
   | `GEMINI_API_KEY` | Your Gemini key |
   | `SECRET_KEY` | Run: `python -c "import secrets;print(secrets.token_urlsafe(48))"` |
   | `SUPERADMIN_EMAIL` | Your email |
   | `SUPERADMIN_PASSWORD` | A strong password |
   | `DASHBOARD_ORIGINS` | Your dashboard URL (fill after Step 4) |

4. After deploy, open Render Shell → run:
   ```bash
   python -m app.cli bootstrap
   ```
5. Test: `https://your-api.onrender.com/health` → should return `{"status":"ok"}`

---

### Step 4 — Deploy the Dashboard + Widget (5 min)

**Using Cloudflare Pages** (recommended — truly free for commercial use):

1. Go to **https://pages.cloudflare.com** → Connect GitHub → select your repo
2. Set build command:
   ```bash
   mkdir -p public && cp -r dashboard/. public/ && cp widget/widget.js public/widget.js
   ```
3. Set output directory: `public`
4. After deploy, edit `dashboard/config.js`:
   ```js
   const BIZBOT_API = "https://your-api.onrender.com";
   const BIZBOT_WIDGET_URL = "https://your-pages.pages.dev/widget.js";
   ```
5. Go back to Render → add your Cloudflare Pages URL to `DASHBOARD_ORIGINS` → redeploy

---

### Step 5 — Keep Render Warm (3 min)

1. Sign up at **https://uptimerobot.com** (free)
2. Add a new **HTTP(S) monitor**:
   - URL: `https://your-api.onrender.com/health`
   - Interval: **5 minutes**

This prevents the 30–60 second cold start for most visitors.

---

### Step 6 — Add Your First Website (5 min)

1. Open `https://your-pages.pages.dev/`
2. Log in with your super admin email + password
3. Click **All Clients → Add a client** (name, type, your email for lead alerts)
4. Open the client → **Settings**: set bot name, greeting, brand color, working hours
5. Go to **Knowledge** → paste the website URL → ✅ tick "I have permission to scrape" → **Build Knowledge Base**
6. Wait 2–5 minutes while it crawls
7. Go to **FAQs** → review auto-generated Q&As → edit if needed → **Publish All**

---

### Step 7 — Embed on ANY Website (1 min)

Go to Dashboard → **Overview** → copy the embed snippet:

```html
<script 
  src="https://your-pages.pages.dev/widget.js" 
  data-key="tk_YOUR_TENANT_API_KEY" 
  data-api="https://your-api.onrender.com" 
  defer>
</script>
```

**Paste this one line before `</body>`** on any website. Works on:

| Platform | Where to paste |
|---|---|
| **Plain HTML** | Before `</body>` in your HTML file |
| **WordPress** | Appearance → Theme Editor → footer.php |
| **Shopify** | Online Store → Themes → Edit code → theme.liquid |
| **Wix** | Settings → Custom Code → Add to Body |
| **Next.js / React** | `app/layout.tsx` or `_document.tsx` using `<Script>` |
| **Any CMS** | Footer code inject / Custom HTML widget |

---

## What the Chatbot Does

| Capability | Details |
|---|---|
| **Answers from your site** | Crawls all pages, PDFs, extracts tables, prices, hours, FAQs |
| **Multi-language** | Answers in English + Hindi (auto-detects Devanagari script) |
| **Lead capture** | Collects name + phone when it can't answer; emails you instantly |
| **Working hours awareness** | Tells visitors if you're open or closed right now |
| **Source citations** | Shows which page the answer came from |
| **FAQ management** | Auto-generates FAQs from crawled content; you review + publish |
| **File upload** | Add PDFs, Word docs, price lists manually |
| **Paste as text** | Add policies, menus, info not on the site |
| **Domain restriction** | Lock the widget to only your authorized domains |
| **Rate limiting** | 12 messages/min per IP, 150 messages/day per tenant |
| **Cold-start UX** | Shows "waking up…" while Render boots; retries for 90 seconds |
| **WhatsApp** | Same knowledge base → WhatsApp Cloud API (optional add-on) |
| **Weekly re-crawl** | GitHub Actions re-crawls weekly to pick up site changes |

---

## Managing Multiple Websites

Each website = one **tenant**. The free tier supports **100+ tenants**:

- Each gets its own API key, bot name, colors, greeting
- Each has its own isolated knowledge base (separate vector search)
- One dashboard manages all of them
- Each gets its own one-line embed snippet

---

## Adding Knowledge Sources

```
Dashboard → (Select Client) → Knowledge
```

| Source type | When to use |
|---|---|
| **Website URL** | Full crawl: all pages + linked PDFs |
| **Single page** | One specific URL only |
| **Upload file** | PDF, Word doc, TXT (max 10 MB) |
| **Paste text** | Price lists, policies, anything as plain text |
| **Manual FAQ** | Write Q&A pairs directly |
| **Business details** | Address, phone, hours shown prominently |

---

## Customizing the Widget

No code changes needed — all configured in Dashboard → Settings per tenant:

| Setting | Effect |
|---|---|
| **Bot name** | Shown in chat header |
| **Greeting** | First message bot sends |
| **Brand color** | Bubble + header color (hex: `#ff5733`) |
| **Working hours** | Bot tells visitors if you're open/closed |
| **Allowed domains** | Restricts which sites can use the API key |

---

## Local Development

```powershell
cd chatbot-platform

# 1. Create virtual environment
python -m venv .venv
.venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment
copy .env.example .env
# Edit .env: set GEMINI_API_KEY and DATABASE_URL

# 4. Start local Postgres with pgvector (Docker)
docker run -d -p 5432:5432 `
  -e POSTGRES_USER=bot `
  -e POSTGRES_PASSWORD=bot `
  -e POSTGRES_DB=botdb `
  pgvector/pgvector:pg16

# 5. Run migrations + create admin
alembic upgrade head
python -m app.cli bootstrap

# 6. Start server
uvicorn app.main:app --reload
# → http://localhost:8000/dashboard/
# → http://localhost:8000/docs  (interactive API docs)

# 7. Scrape a site from the CLI
python -m app.cli scrape --tenant YOUR_SLUG --url https://example.com --confirm-permission

# 8. Test the widget
# Edit widget/demo.html — put your tenant API key in
# Open: http://localhost:8000/widget/demo.html
```

---

## Weekly Auto Re-Crawl (GitHub Actions)

Already configured in `.github/workflows/rescrape.yml`. Add these **GitHub repo secrets**:

| Secret | Value |
|---|---|
| `DATABASE_URL` | Your Neon connection string |
| `GEMINI_API_KEY` | Your Gemini key |
| `SECRET_KEY` | Same value as in Render |

Runs every Sunday. Only re-crawls tenants with "Re-scrape weekly" enabled. Only re-embeds chunks that changed.

---

## Project Structure

```
chatbot-platform/
├── app/
│   ├── main.py           FastAPI app + CORS middleware
│   ├── config.py         All settings (read from .env)
│   ├── models.py         DB models: Tenant, Chunk, Conversation, Lead…
│   ├── prompts.py        All LLM prompts (injection-resistant)
│   ├── routes/
│   │   ├── chat.py       POST /api/chat  ← widget calls this
│   │   ├── admin.py      Dashboard API: KB, FAQs, leads, stats
│   │   ├── auth.py       Login / JWT
│   │   └── whatsapp.py   WhatsApp webhook
│   └── services/
│       ├── crawler.py    Website crawler (robots.txt, sitemap, rate-limit, SSRF guard)
│       ├── chunker.py    Split text into ~500-token chunks with headings
│       ├── embedder.py   Embed chunks → store in pgvector
│       ├── rag.py        Vector search + Gemini answer generation
│       ├── chat_service.py  Chat logic (memory, lead capture, daily cap)
│       ├── leads.py      Lead state machine + save
│       └── gemini.py     Gemini API client (chat + embeddings)
├── dashboard/
│   ├── index.html        Admin UI (pure HTML/JS, no framework needed)
│   ├── app.js            Dashboard logic
│   └── config.js         ← EDIT THIS: set your API + widget URLs
├── widget/
│   ├── widget.js         The embeddable chat widget (shadow DOM, zero deps)
│   └── demo.html         Local test page
├── alembic/              DB migrations
├── .env.example          Copy → .env, fill in keys
├── render.yaml           Render blueprint (one-click deploy)
└── requirements.txt      Python dependencies
```

---

## Troubleshooting

| Problem | Fix |
|---|---|
| Widget shows "Chat unavailable" | Check API key matches tenant in Dashboard → Overview |
| Widget shows "not enabled for this website" | Add domain in Settings → Allowed Domains |
| Crawl finds 0 pages | Site may block bots — try "Single page" source or paste text manually |
| Answers are wrong or outdated | Re-crawl: Knowledge → Build Knowledge Base |
| Render takes 60s to respond | Add UptimeRobot on `/health` every 5 min |
| 429 errors from Gemini | Set `GEMINI_CHAT_MODEL=gemini-2.5-flash-lite` in Render env vars |
| DB connection errors | Use the **pooled** Neon URL (contains `-pooler` in hostname) |
| Dashboard blank / 403 | Add dashboard URL to Render's `DASHBOARD_ORIGINS` env var |

---

## Security Notes

- Widget API key is **public by design** (it's in the page source) — protect quota with **Allowed Domains**
- Admin access is JWT-protected (12-hour sessions)  
- Scraped content is **prompt-injection sanitized** before going to Gemini
- WhatsApp tokens stored **encrypted** (Fernet) in the DB
- Rate limits: 12 msg/min/IP + 150 msg/day/tenant prevent abuse
