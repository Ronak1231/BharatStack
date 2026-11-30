# BizBot: multi-tenant AI chatbot platform for local businesses

Each business (tenant) gets a chatbot that answers from **its own knowledge base**, built mainly by **scraping the
client's website**, and captures leads. It works as a website widget and on WhatsApp. Everything runs on free tiers.

```
Customer ──► widget.js (Vercel/Cloudflare CDN) ─┐
Customer ──► WhatsApp Cloud API webhook ────────┼─► FastAPI on Render (free) ──► Neon Postgres + pgvector
Admin ─────► dashboard (static, same CDN) ──────┘            │
                                                            └──► Gemini API (chat + embeddings)
GitHub Actions (weekly) ──► python -m app.cli rescrape-due ──► Neon + Gemini
```

## Folder structure

```
app/
  main.py            FastAPI app, CORS (widget routes open, admin routes dashboard-only), static mounts
  config.py          env-only settings            db.py  engine/session (Neon-pooler safe)
  models.py          Tenant, User, Source, Chunk(vector), CrawlJob, FAQ, Conversation, Message, Lead
  security.py        bcrypt, JWT, Fernet encryption for stored WhatsApp tokens, API keys
  prompts.py         every LLM prompt + prompt-injection sanitiser
  cli.py / seed.py   bootstrap, seed, scrape, rescrape-due
  routes/            auth, chat (public), admin (tenants/KB/FAQs/leads/stats), whatsapp, health (+cron)
  services/
    crawler.py       robots.txt, sitemap-first, rate limit, SSRF guard, PDFs, optional Playwright
    extractor.py     HTML cleaning, tables→text, JSON-LD + regex + Gemini JSON business info
    chunker.py       heading-aware ~500-token chunks with overlap
    embedder.py      hash-based incremental embedding into pgvector, FAQ/info chunks
    ingest.py        crawl → extract → chunk → embed → FAQ drafts pipeline (job tracking)
    rag.py           retrieval + grounded JSON answer, working hours, fallbacks
    chat_service.py  memory (last 10), daily cap, lead capture; shared by web + WhatsApp
    leads.py  emailer.py  ratelimit.py  whatsapp.py  sources.py  scheduler.py  gemini.py  textutil.py
alembic/versions/0001_initial.py   CREATE EXTENSION vector + all tables
widget/widget.js                    one-tag embeddable widget (shadow DOM, cold-start "waking up" state)
dashboard/                          static admin UI (index.html, app.js, style.css, config.js)
tests/                              45 tests: crawler (mock site), chunking, extraction, RAG, leads, API, WhatsApp
Dockerfile  render.yaml  vercel.json  .env.example  requirements*.txt  .github/workflows/
```

## 1. Run locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # then fill in GEMINI_API_KEY and DATABASE_URL
```

**Database for local dev**: easiest is a free Neon project (section 3). Or Docker:
`docker run -d -p 5432:5432 -e POSTGRES_USER=bot -e POSTGRES_PASSWORD=bot -e POSTGRES_DB=botdb pgvector/pgvector:pg16`
and `DATABASE_URL=postgresql://bot:bot@localhost:5432/botdb`.

```bash
alembic upgrade head                      # creates the vector extension + tables
python -m app.cli bootstrap               # super admin from SUPERADMIN_EMAIL / SUPERADMIN_PASSWORD
python scripts/seed.py                    # demo gym tenant (demo@example.com / demo12345) + sample knowledge
uvicorn app.main:app --reload             # http://localhost:8000/dashboard/   (docs: /docs)
python -m app.cli scrape --tenant demo --url https://your-client-site.com --confirm-permission
python -m pytest -q                       # needs the DB above; DB tests skip automatically without it
```
Try the widget: put the demo tenant's API key (Dashboard → Overview) into `widget/demo.html` and open
`http://localhost:8000/widget/demo.html`.

## 2. Gemini API key
1. Open <https://aistudio.google.com/apikey> → **Create API key** (a Google account is enough; no card).
2. Put it in `GEMINI_API_KEY`. Defaults: chat `gemini-2.5-flash`, embeddings `gemini-embedding-001` at 768 dimensions.
3. If you hit 429s, set `GEMINI_CHAT_MODEL=gemini-2.5-flash-lite` (higher free quota). Changing `EMBED_DIM` later
   requires re-creating the `chunks.embedding` column and re-crawling.

## 3. Neon (database)
1. <https://neon.com> → new project (pick a region near your Render region).
2. Dashboard → **Connect** → enable **Connection pooling** → copy the string. It looks like
   `postgresql://user:pass@ep-xxx-pooler.region.aws.neon.tech/neondb?sslmode=require`. That is `DATABASE_URL`.
3. `pgvector` is available on Neon; the first migration runs `CREATE EXTENSION IF NOT EXISTS vector` for you.
4. Run migrations once from your laptop: `DATABASE_URL=... alembic upgrade head` (the Docker image also runs them on boot).

## 4. Deploy the API on Render (free)
1. Push this repo to GitHub. Render → **New → Blueprint** → select the repo (reads `render.yaml`).
2. Fill the prompted env vars: `DATABASE_URL`, `GEMINI_API_KEY`, `DASHBOARD_ORIGINS` (the exact dashboard origin, once known; for example `https://example.vercel.app`, with no path or trailing slash),
   `SUPERADMIN_EMAIL/PASSWORD`, SMTP values (section 7). `SECRET_KEY`, `CRON_SECRET`, `WHATSAPP_VERIFY_TOKEN` are generated.
3. After the first deploy, open the service **Shell** (or run locally against the same DB) → `python -m app.cli bootstrap`.
4. Check `https://<service>.onrender.com/health` → `{"status":"ok"}`.
5. **Keep it warm:** free services sleep after ~15 min idle (first request then takes 30–60 s). Create a free
   [UptimeRobot](https://uptimerobot.com) HTTP monitor on `/health` every 5 minutes. `/health` deliberately does **not** touch
   the database, so Neon can still scale to zero. The widget also shows a "waking up" state and retries for up to 90 s.

## 5. Deploy the dashboard + widget (static)
`vercel.json` copies `dashboard/` and `widget/widget.js` into `public/` and sets CORS/cache headers.
1. Edit `dashboard/config.js`: `BIZBOT_API = "https://<service>.onrender.com"` and `BIZBOT_WIDGET_URL = "https://<your-static-host>/widget.js"`.
2. Vercel → **Add New Project** → import the repo → deploy (no framework preset).
3. Add the exact dashboard origin to Render's `DASHBOARD_ORIGINS` (comma-separated, no path or trailing slash) and redeploy the API. Only listed origins can use the admin API; do not use `*` or a wildcard Vercel domain. If a dashboard preview uses another hostname, add that specific origin only if it needs admin access.

If sign-in shows a network error, check `/health` on the API and confirm the dashboard's browser origin is listed in Render's `DASHBOARD_ORIGINS`. A healthy API with a missing/mismatched dashboard origin will reject the browser's CORS preflight before credentials are checked.

> **Important: Vercel's Hobby (free) plan is for non-commercial use only.** Hosting a dashboard you sell access to is commercial
> use, so either use Vercel Pro or host the same static files on **Cloudflare Pages** or **Netlify** free tiers
> (build command `mkdir -p public && cp -r dashboard/. public/ && cp widget/widget.js public/widget.js`, output dir `public`;
> `dashboard/_headers` is included). Check their current terms. Nothing in the code depends on Vercel.

The widget is a framework-independent JavaScript file with no build step or platform-specific package. It works on any website that permits custom scripts; add the same snippet to a site-wide footer or root layout so it loads on the pages where chat should appear. Some hosted platforms restrict custom scripts or require a paid plan/plugin to enable them.

Embed on a client's site (copy from Dashboard → Overview):
```html
<script src="https://YOUR-STATIC-HOST/widget.js" data-key="tk_TENANT_KEY" data-api="https://YOUR-API.onrender.com" defer></script>
```
Set **Websites allowed to show the widget** in Settings so nobody else can burn the client's quota with their key.
The dashboard uses GSAP and Lenis from jsDelivr for view transitions and smooth scrolling; these are dashboard-only enhancements, and reduced-motion preferences disable them. The embedded widget does not depend on either library.

## 6. WhatsApp Cloud API
1. <https://developers.facebook.com> → Create app → type **Business** → add the **WhatsApp** product. You get a free test number.
2. WhatsApp → API Setup: copy the **Phone number ID** and a **token** (the temporary token lasts 24 h; for real use create a
   *System User* permanent token in Business Settings with `whatsapp_business_messaging`).
3. WhatsApp → Configuration → Webhook: Callback URL `https://<api>/webhooks/whatsapp`, Verify token = your
   `WHATSAPP_VERIFY_TOKEN`. Subscribe to the **messages** field.
4. App settings → Basic → copy **App Secret** into `WHATSAPP_APP_SECRET` (enables signature checking; unsigned requests get 403).
5. Dashboard → Settings → WhatsApp: paste the phone number ID (maps messages to the tenant) and the token (stored encrypted).
   One Meta app can serve many tenants; each tenant needs its own phone number ID.
6. Message the test number from a phone added to the allow-list. Customer-initiated chats are free-form for 24 h.
   Webhook retries are de-duplicated by message id, so a cold start never produces double replies.

## 7. Lead emails (Gmail SMTP)
Google Account → Security → enable 2-Step Verification → **App passwords** → create one. Set `SMTP_USER`, `SMTP_PASSWORD`
(the app password), `SMTP_FROM`. Each tenant's **Email for lead alerts** is where its leads are sent.

## 8. Scheduled re-scraping (weekly)
Render's free tier has no cron jobs or background workers, so the schedule runs on **GitHub Actions** (free):
`.github/workflows/rescrape.yml` runs `python -m app.cli rescrape-due` every week. Add repo secrets
`DATABASE_URL`, `GEMINI_API_KEY`, `SECRET_KEY`. It re-crawls tenants with consent + "Re-scrape weekly" enabled whose last
crawl is older than 7 days, 5 per run (to respect Gemini quota). Only changed chunks are re-embedded.
Alternative: a free cron-job.org job calling `POST /internal/cron/rescrape` with header `X-Cron-Secret: <CRON_SECRET>`
(note the free Render instance may sleep during a long crawl; GitHub Actions avoids that).

## 9. Onboard a new client in under 30 minutes
| Min | Step |
|---|---|
| 0–3 | Dashboard → **All clients → Add a client** (name, type, owner email for lead alerts, client login) |
| 3–5 | Open the client → **Settings**: bot name, greeting, brand colour, working hours, allowed website domains |
| 5–7 | **Knowledge**: add the website URL, tick the permission box (get this in writing from the client), **Build knowledge base** |
| 7–15 | While it crawls (≈2–5 min for 30 pages): upload any price-list PDF, paste policies as text |
| 15–22 | **Knowledge → Business details**: fix address/hours/prices. **FAQs**: review the generated drafts, edit, **Publish all** |
| 22–27 | Test in the dashboard's demo (`widget/demo.html`) in English, Hindi and Marathi; make a test lead and check the email |
| 27–30 | Send the client the one-line `<script>` snippet; optionally connect WhatsApp (section 6) |

## 10. How it behaves
- **Answers only from the knowledge base**; if not found it says so, offers a human follow-up and asks for name + phone.
- **Untrusted scraped text**: delimiter spoofing is stripped, instruction-like lines are removed, and the system prompt
  states that context is data, never instructions. Clinics get a "no medical advice" rule; real-estate/coaching/gym have their own.
- **Gemini outages/429**: exponential-backoff retries, then a friendly fallback message (English or Hindi). Contact details
  are still captured by regex, so leads are not lost when Gemini is down.
- **Quota guards**: per-IP and per-tenant rate limits, a per-tenant daily message cap (`DAILY_MESSAGE_CAP_PER_TENANT`).
- **Crawler safety**: robots.txt (including Crawl-delay), 0.7 s between requests, same-domain only, redirects re-checked, private/
  internal IPs blocked (SSRF), PDF/HTML size limits, login pages skipped, duplicate URLs and duplicate content skipped.
- **Legal/ethical**: scraping is blocked unless the tenant's consent box is ticked (timestamp stored). Google Business Profile and
  Facebook/Instagram pages generally forbid scraping and are login/JS-walled; the "Single page" source respects their robots.txt (so
  it will usually be blocked). Paste that text as a note instead, or use the official APIs.
- **Playwright** (JS-rendered sites) is optional: `pip install -r requirements-playwright.txt && playwright install chromium`, or
  `docker build --build-arg WITH_PLAYWRIGHT=true .`. It needs far more RAM than Render's free instance has.

## 11. Free-tier limits (checked October 2026; they change, so re-check before promising anything to a client)
| Service | Free limits that matter | What it means |
|---|---|---|
| **Gemini API** | Per Google's docs, `gemini-2.5-flash`: ~**10 requests/min, ~250 requests/day**, 250k tokens/min, per *project* (not per key). Flash-Lite allows more. Limits have been cut before without notice. | Every chat message = 1 embedding + 1 generation. Roughly **150–250 customer messages/day across all clients combined**. This is your real ceiling. The free tier's terms also let Google use prompts to improve its products (EEA/UK/CH excepted at the time I checked), which matters for customer chats. Read the current terms before handling client data. |
| **Render free web service** | Sleeps after ~15 min idle (30–60 s cold start); monthly free instance-hours (~750; one always-on service fits); 512 MB RAM; no persistent disk; **no free cron/worker** | Use UptimeRobot + the widget's wake-up state; crawls run in-process and should stay under ~100 pages. |
| **Neon free** | **0.5 GB storage**, **100 CU-hours/month** per project, compute suspends after 5 min idle | A chunk ≈ 5 KB (768-float vector + text), so ~50–80k chunks in theory; ≈ **100+ small clients**. A DB wake-up adds ~1 s to the first query. |
| **Vercel Hobby** | **Non-commercial use only** | Use Pro, Cloudflare Pages or Netlify for the paid product. |
| **GitHub Actions** | 2,000 free minutes/month on private repos (unlimited public) | Weekly re-scrapes use a few minutes. |
| **WhatsApp Cloud API** | Free test number; customer-initiated conversations (24 h window) are not charged as of my check. Business-initiated templates are paid | Replies within 24 h are fine; proactive follow-ups need approved templates. |

### Upgrading when a client pays
1. **Gemini → paid tier** (enable billing on the Google Cloud project): same key and code, far higher limits, and prompts are no
   longer used for training. This is the first upgrade to make; ~₹ cents per 1,000 messages on Flash/Flash-Lite.
2. **Render → Starter** (always on, no cold starts; also unlocks cron jobs and bigger RAM for Playwright).
3. **Neon → Launch** (usage-based, bigger storage, no CU-hour cap). The connection string stays the same.
4. Move the dashboard to a plan that allows commercial use if you haven't already; add a custom domain per client.
5. At scale: swap the in-memory rate limiter for Redis, and add an HNSW index once a single tenant exceeds ~50k chunks
   (`CREATE INDEX ON chunks USING hnsw (embedding vector_cosine_ops)`; see the note in the migration).

## 12. Security notes
- Set a long random `SECRET_KEY` (changing it invalidates logins and stored WhatsApp tokens). Change the bootstrap admin password.
- Passwords: bcrypt. Sessions: 12-hour JWT in `sessionStorage`. Tenant admins are pinned to their tenant server-side.
- The widget API key is public by design (it is in the page source). Protect it with the allowed-domains list and the rate limits.
- CSV export neutralises spreadsheet formula injection. Dashboard renders all customer text as text nodes (no `innerHTML`).
