# Build 2036 Hackathon — Master Submission & Execution Guide (BizBot)

> **Event:** Build 2036 (TiE Global Summit 2026 Indore × Hack2Skill)  
> **Team Name:** **BharatStack**  
> **Selected Track:** **The Rise of New India** (`Indore & MP · Bharat · Regional Growth`)  
> **Project:** **BizBot** — Multi-Tenant Vernacular AI Chatbot & Lead-Capture Platform for MSMEs  
> **Submission Deck File:** [`BizBot_Build2036_Submission_Deck.pptx`](./BizBot_Build2036_Submission_Deck.pptx) (built from `Build 2036 _ Prototype Submission Deck Template.pptx`)

---

## 0. Team Creation Details (Hack2Skill Portal)

- **Team Name:** `BharatStack`
- **Team Description (for H2S Team Profile — `342 chars`):**
  ```text
  BharatStack builds zero-cost, vernacular AI infrastructure for Tier-2 and Tier-3 MSMEs in Indore and Madhya Pradesh. Our flagship prototype, BizBot, turns any small business's website URL into a grounded Hindi/English assistant on web and WhatsApp within minutes—automating 24x7 customer support and lead capture without technical staff.
  ```
- **Teammate Recruitment Pitch (if inviting members on Discord / WhatsApp):**
  ```text
  Team BharatStack is building BizBot for Build 2036 (The Rise of New India). Our FastAPI + Gemini + pgvector + WhatsApp AI prototype is already working! Looking for 1–2 teammates for product storytelling, 2-min demo video/pitching, and testing local Indore MSME websites.
  ```

---

## 1. Ready-to-Paste Submission Form Fields

All required text fields below are verified to be well under the **1,024-character** limit.

### 1.1 Challenges (Dropdown)
Select:
> **The Rise of New India**

*(Why: Directly targets Indore & Madhya Pradesh MSME digitization — coaching centres, clinics, gyms, restaurants, and local shops.)*

### 1.2 Prototype Brief (`551 / 1024 characters`)
```text
BizBot is a multi-tenant AI chatbot platform that helps small businesses in Indore and Madhya Pradesh go digital without technical staff. A business shares its website URL; BizBot crawls it, builds a private knowledge base, and launches a Hindi/English assistant on a website widget and WhatsApp within minutes. It answers customer questions grounded in the business's own content, captures leads, and hands off to the owner when it cannot answer. A dashboard lets owners review conversations, leads and FAQs. Built entirely on free-tier infrastructure so any MSME can afford it.
```

### 1.3 Tech Stack (`325 / 1024 characters`)
```text
Python, FastAPI, SQLAlchemy, Alembic, PostgreSQL (Neon) with pgvector, Google Gemini API (gemini-2.5-flash & gemini-embedding-001), RAG pipeline, BeautifulSoup/lxml crawler with robots.txt and SSRF protection, WhatsApp Cloud API, Shadow DOM JavaScript widget and admin dashboard, Docker, Render, Vercel, GitHub Actions, pytest.
```

### 1.4 GitHub Public Repository Link *(Required)*
- Push this folder to a **public** GitHub repository and paste its URL:
  `https://github.com/<YOUR_USERNAME>/<YOUR_REPO>`

### 1.5 Demo Video Link *(Required)*
- Upload a **2-minute** screen recording with voiceover to YouTube (Unlisted) or Google Drive ("Anyone with the link can view") and paste the URL.

### 1.6 Deployed Link *(Optional)*
- **Dashboard / Widget (Vercel):** `https://web-chat-bot-pearl.vercel.app`
- **Backend API (Render):** `https://web-chatbot-ipyv.onrender.com` *(Health: `/health`)*
- *(Note: Render free tier sleeps after 15 min idle, taking ~30–60s to wake on first request; warm it up before judging or rely on the demo video.)*

### 1.7 Solution Deck / PPT Upload *(Required)*
- Upload [`BizBot_Build2036_Submission_Deck.pptx`](./BizBot_Build2036_Submission_Deck.pptx).
- **Before uploading**, open it and replace the bracketed placeholders on **Slide 1** (`Team Name`, `Team Leader Name`) and **Slide 13** (`GitHub Repo URL`, `Demo Video URL`).

---

## 2. Step-by-Step Completion Checklist

### Step A — Push Clean Public GitHub Repo (~10 min)
Verify `.env`, `*.db`, `*.pem`, `*.key`, and `.venv/` are ignored by `.gitignore` (already configured). Never commit real API keys!

```powershell
# From C:\Users\ronak\Documents\Web-ChatBot-main
git init
git add .
git status          # Confirm .env and .venv are NOT listed
git commit -m "BizBot: Build 2036 hackathon prototype submission"
git branch -M main
git remote add origin https://github.com/<YOUR_USERNAME>/<YOUR_REPO>.git
git push -u origin main
```

### Step B — Record the 2-Minute Demo Video (~20 min)
Run locally (zero cold starts!) or against your live deployment:

1. **Start local stack (if recording locally):**
   ```powershell
   .\.venv\Scripts\activate
   copy .env.example .env   # Fill in DATABASE_URL (Neon) and GEMINI_API_KEY
   alembic upgrade head
   python -m app.cli bootstrap
   python scripts/seed.py
   uvicorn app.main:app --reload
   ```
   Open Dashboard: `http://localhost:8000/dashboard/`  
   Open Widget Demo: `http://localhost:8000/widget/demo.html`

2. **2-Minute Recording Script:**
   - **0:00–0:20 (Problem & Hook):**  
     *"Small businesses in Indore and across MP—clinics, coaching classes, gyms, and local restaurants—lose customers every evening because nobody can answer repetitive questions in Hindi and English 24/7. BizBot fixes this in under 5 minutes for ₹0."*
   - **0:20–0:55 (Zero-Code Onboarding):**  
     Show Dashboard → **All clients → Add a client** → **Knowledge** → Paste business website URL, check permission box, click **Build knowledge base** → Show crawled chunks, auto-extracted business info (address/phone/hours/prices), and **FAQs → Publish all**.
   - **0:55–1:30 (Live Multilingual Chat + Lead Capture):**  
     Open the **Website Widget** (`widget/demo.html` or Overview embed snippet). Ask a question in English (e.g., timings/pricing), then ask in **Hindi** (e.g., `"क्या रविवार को खुला रहता है? फीस कितनी है?"` or `"मेरा नाम राहुल है, नंबर 9876543210 है, मुझे कॉल बैक चाहिए"`). Highlight source citation pills and instant Hindi response.
   - **1:30–2:00 (Dashboard Conversations, Leads & WhatsApp):**  
     Switch back to Dashboard → **Conversations** (show full transcript) → **Leads** (show captured lead with Name, Phone, Need, Status dropdown, and **Download CSV**) → **Overview** (show 1-line `<script>` embed & WhatsApp webhook). Close with: *"Built 100% on free-tier infra so every MSME in New India can go digital."*

### Step C — Finalize & Upload Deck (~5 min)
1. Open [`BizBot_Build2036_Submission_Deck.pptx`](./BizBot_Build2036_Submission_Deck.pptx) in PowerPoint / Google Slides.
2. Fill in **Slide 1** (`Team Name :`, `Team Leader Name :`) and **Slide 13** (`GitHub URL`, `Demo Video URL`).
3. Optional: Drop 1–2 real screenshots of your live screen onto Slide 10 if you want extra visual punch (clean prototype mockups are already embedded!).
4. Save/Export and upload to the H2S submission portal.

---

## 3. Code Changes Made for Hackathon Readiness

To ensure the repository is clean, secure, and reproducible out-of-the-box:
1. **`.env.example` & `render.yaml`:** Updated `GEMINI_CHAT_MODEL` from invalid `gemini-3.5-flash-lite` to `gemini-2.5-flash` (matching `app/config.py`, `app/services/gemini.py`, and `README.md`).
2. **`vercel.json`:** Added the missing Vercel build/header configuration referenced in `README.md` (`dashboard/` + `widget/widget.js` + `widget/demo.html`, CORS `*` for `/widget.js`, security headers).
3. **`widget/widget.js`:** Replaced hardcoded Pune restaurant `defaultPills` with generic MSME starter pills (`Timings & Hours`, `Pricing & Plans`, `Location & Contact`, `Request a Callback`) while keeping `widget/demo.html`'s custom `data-starter-pills` intact.
4. **`dashboard/config.js`:** Added automatic `localhost` / `127.0.0.1` detection so local demos talk directly to `http://localhost:8000` while deployed builds continue pointing to Render + Vercel.
5. **`app/routes/admin.py` & `tests/test_api.py`:** Added rate limiting (`admin_limiter` and `crawl_limiter`) to admin endpoints and upload/crawl routes in compliance with `AGENTS.md` security rules.

---

## 4. Architecture & Security Highlights (For Judge Q&A)

| Area | How BizBot Implements It |
|---|---|
| **Multi-Tenant Isolation** | Every `chunks`, `sources`, `faqs`, `conversations`, `leads` query filters by `tenant_id`. Tenant admins are pinned server-side via JWT (`app/routes/deps.py`). |
| **Grounded RAG + Prompt-Injection Guard** | `prompts.py` strips delimiter spoofing (`</context>`, `<|im_start|>`) and instruction-like lines before embedding into `<context>`. Only answers from retrieved chunks (`rag_max_distance <= 0.8`, `top_k = 6`). |
| **No Hallucinated Leads** | `app/services/leads.py` only accepts phone numbers extracted by regex from the customer's own messages—never model-invented numbers. |
| **Crawler Safety (SSRF & Ethics)** | `app/services/crawler.py` validates `is_global` IP on every hop/redirect (`assert_public_url`), enforces `robots.txt` + `Crawl-delay`, blocks private/metadata IPs (`127.0.0.1`, `169.254.169.254`), skips login forms, and requires explicit owner consent timestamp. |
| **Secrets & Data Protection** | Passwords hashed with `bcrypt` (strict 72-byte check), WhatsApp tokens encrypted at rest with `Fernet`, CSV export neutralizes formula injection (`=`, `+`, `-`, `@`), dashboard uses safe DOM nodes (no `innerHTML`). |

---

## 5. Slide-by-Slide Pitch Cheat Sheet (`BizBot_Build2036_Submission_Deck.pptx`)

1. **Slide 1 — Title:** Team details + Problem Statement (MSME digitization in Indore & MP).
2. **Slide 2 — Prototype Brief:** What BizBot does in 3 steps + key impact numbers.
3. **Slide 3 — Opportunity & USP:** Why existing chatbots fail MSMEs + BizBot's zero-code, grounded, ₹0-infra USP.
4. **Slide 4 — Features:** 6 core capabilities (Smart Crawler, Hindi/English RAG, Widget+WhatsApp, Lead Capture, Auto-FAQs, Security).
5. **Slide 5 — Process Flow:** Dual swimlane diagram (Owner Onboarding + Customer Chat & Lead Capture).
6. **Slide 6 — Wireframes:** Visual layouts of Admin Dashboard, Shadow DOM Widget, and WhatsApp flow.
7. **Slide 7 — Architecture:** End-to-end system diagram (Channels → FastAPI → Services → Neon pgvector & Gemini API → GitHub Actions).
8. **Slide 8 — Tech Stack:** Categorized breakdown matching the submission form.
9. **Slide 9 — Implementation Cost:** ₹0/month free-tier pilot vs. scalable SaaS unit economics.
10. **Slide 10 — Prototype Snapshots:** UI showcases of the live Dashboard & Tandoor & Table Widget.
11. **Slide 11 — Benchmarking & Performance:** Verified unit tests, security audit checks, chunk storage & quota math.
12. **Slide 12 — Future Roadmap:** Agentic booking tools, Owner Unanswered-Query Insights, Voice/ONDC integration.
13. **Slide 13 — GitHub & Demo URLs:** Links to public repo, 2-min demo video, and optional live deployment.
14. **Slide 14 — Track Alignment:** "The Rise of New India" — Indore/MP MSME transformation toward 2036.
15. **Slide 15 — Thank You:** Official Build 2036 closing slide.
