"""HTML -> clean markdown-ish text + structured business info (regex, JSON-LD, Gemini)."""
import json
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin

from bs4 import BeautifulSoup, NavigableString, Tag

from app import prompts
from app.services import gemini
from app.services.textutil import find_emails, find_phones

STRIP_TAGS = ["script", "style", "noscript", "iframe", "svg", "canvas", "form", "button", "select",
              "input", "textarea", "nav", "footer", "aside", "template", "dialog"]
NOISE_TOKEN_RE = re.compile(
    r"^(cookie[-_a-z]*|consent[-_a-z]*|gdpr[-_a-z]*|cc-window|popup|modal|newsletter|advert[-_a-z]*|ads?|"
    r"adsbygoogle|sponsor[-_a-z]*|breadcrumbs?|sidebar|social-share|share-buttons|skip-link)$", re.I)
BLOCK_TAGS = {"p", "div", "section", "article", "main", "ul", "ol", "li", "tr", "table", "blockquote", "pre",
              "dl", "dt", "dd", "figure", "figcaption", "address", "details", "summary", "br", "header"}
DAY_RE = re.compile(r"\b(mon|tue|wed|thu|fri|sat|sun)[a-z]*\b", re.I)
TIME_RE = re.compile(r"\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)|\d{1,2}:\d{2}", re.I)
PRICE_RE = re.compile(r"(₹|rs\.?|inr|\$|€|£)\s?\d[\d,]*(?:\.\d+)?", re.I)
SOCIAL_HOSTS = {"facebook.com": "facebook", "instagram.com": "instagram", "twitter.com": "twitter",
                "x.com": "twitter", "linkedin.com": "linkedin", "youtube.com": "youtube",
                "wa.me": "whatsapp", "api.whatsapp.com": "whatsapp"}


@dataclass
class PageContent:
    url: str
    title: str
    text: str
    headings: list[str] = field(default_factory=list)
    info: dict = field(default_factory=dict)


def _table_to_text(table: Tag) -> str:
    rows = [[c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])] for tr in table.find_all("tr")]
    rows = [r for r in rows if any(r)]
    if not rows:
        return ""
    has_header = table.find("th") is not None and len(rows) > 1
    headers = rows[0] if has_header else []
    lines = []
    for r in rows[1:] if has_header else rows:
        if headers and len(headers) == len(r):
            lines.append("- " + "; ".join(f"{h}: {c}" for h, c in zip(headers, r) if c))
        else:
            lines.append("- " + " | ".join(c for c in r if c))
    return "\n".join(lines)


def _jsonld(soup: BeautifulSoup) -> list[dict]:
    out: list[dict] = []
    for s in soup.find_all("script", type=re.compile("ld\\+json", re.I)):
        try:
            data = json.loads(s.string or s.get_text() or "")
        except (json.JSONDecodeError, TypeError):
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            d = stack.pop()
            if isinstance(d, dict):
                out.append(d)
                stack.extend(d.get("@graph", []) if isinstance(d.get("@graph"), list) else [])
    return out


def _as_list(v) -> list:
    return v if isinstance(v, list) else ([] if v in (None, "") else [v])


def _info_from_jsonld(items: list[dict]) -> dict:
    info: dict = {}
    for d in items:
        types = " ".join(map(str, _as_list(d.get("@type"))))
        if not re.search(r"Business|Organization|Gym|Clinic|Dentist|Physician|Hospital|School|Place|RealEstate|"
                         r"Store|HealthClub|Medical|Educational|SportsActivity|Restaurant|FoodEstablishment|Hotel|Cafe",
                         types, re.I):
            continue
        info.setdefault("business_name", d.get("name"))
        addr = d.get("address")
        if isinstance(addr, dict):
            parts = [addr.get(k) for k in ("streetAddress", "addressLocality", "addressRegion", "postalCode",
                                           "addressCountry") if isinstance(addr.get(k), str)]
            if parts:
                info.setdefault("address", ", ".join(parts))
        elif isinstance(addr, str):
            info.setdefault("address", addr)
        if d.get("telephone"):
            info.setdefault("phones", []).extend(find_phones(str(d["telephone"])))
        if d.get("email"):
            info.setdefault("emails", []).extend(find_emails(str(d["email"])))
        for h in _as_list(d.get("openingHours")):
            info.setdefault("opening_hours", []).append(str(h))
        for spec in _as_list(d.get("openingHoursSpecification")):
            if isinstance(spec, dict):
                days = ", ".join(str(x).rsplit("/", 1)[-1] for x in _as_list(spec.get("dayOfWeek")))
                info.setdefault("opening_hours", []).append(f"{days} {spec.get('opens', '')}-{spec.get('closes', '')}".strip())
        if d.get("priceRange"):
            info.setdefault("prices", []).append(f"Price range: {d['priceRange']}")
        for s in _as_list(d.get("sameAs")):
            _add_social(info, str(s))
    return info


def _add_social(info: dict, href: str) -> None:
    low = href.lower()
    if any(x in low for x in ("sharer", "share?", "intent/tweet", "/share/", "dialog/share")):
        return
    for host, name in SOCIAL_HOSTS.items():
        if re.search(rf"(^|//|\.){re.escape(host)}/", low):
            info.setdefault("social_links", {}).setdefault(name, href)
            return


def extract_contact_info(soup: BeautifulSoup, url: str, jsonld: list[dict]) -> dict:
    """Regex + JSON-LD structured info. Runs on the FULL page (footers hold the contact details)."""
    info = _info_from_jsonld(jsonld)
    text = soup.get_text("\n", strip=True)
    phones = [p for a in soup.select("a[href^='tel:']") for p in find_phones(a["href"][4:])]
    info["phones"] = list(dict.fromkeys(info.get("phones", []) + phones + find_phones(text)))[:5]
    mails = [a["href"][7:].split("?")[0] for a in soup.select("a[href^='mailto:']")]
    info["emails"] = list(dict.fromkeys(info.get("emails", []) + [m.lower() for m in mails] + find_emails(text)))[:5]
    for a in soup.find_all("a", href=True):
        _add_social(info, urljoin(url, a["href"]))
    if "address" not in info:
        addr = soup.find("address")
        if addr and 10 < len(addr.get_text(" ", strip=True)) < 300:
            info["address"] = addr.get_text(", ", strip=True)
    hours = list(info.get("opening_hours", []))
    for line in text.splitlines():
        if len(line) < 120 and DAY_RE.search(line) and TIME_RE.search(line) and line not in hours:
            hours.append(line.strip())
    info["opening_hours"] = hours[:8]
    prices = list(info.get("prices", []))
    for line in text.splitlines():
        if 4 < len(line) < 140 and PRICE_RE.search(line) and line not in prices:
            prices.append(line.strip())
    info["prices"] = prices[:30]
    return {k: v for k, v in info.items() if v}


def _clean_soup(soup: BeautifulSoup) -> None:
    for t in soup.find_all(STRIP_TAGS):
        if not t.decomposed:
            t.decompose()
    for el in soup.find_all(["header", "div", "section", "ul"]):
        if el.decomposed:
            continue
        if el.name == "header" and len(el.find_all("a")) > 3:
            el.decompose()
            continue
        tokens = el.get("class", []) + [el.get("id", "")]
        if el.get("role") in ("navigation", "banner", "contentinfo", "dialog") or \
                any(NOISE_TOKEN_RE.match(t) for t in tokens if t):
            el.decompose()


def html_to_text(soup: BeautifulSoup) -> tuple[str, list[str]]:
    _clean_soup(soup)
    root = soup.find("main") or soup.find("article") or soup.body or soup
    for table in root.find_all("table"):
        table.replace_with(NavigableString("\n" + _table_to_text(table) + "\n"))
    headings: list[str] = []
    for h in root.find_all(re.compile(r"^h[1-6]$")):
        txt = h.get_text(" ", strip=True)
        if txt:
            headings.append(txt)
            h.replace_with(NavigableString("\n\n" + "#" * int(h.name[1]) + " " + txt + "\n\n"))
        else:
            h.decompose()
    for li in root.find_all("li"):
        li.insert(0, NavigableString("\n- "))
    for br in root.find_all("br"):
        br.replace_with(NavigableString("\n"))
    for el in root.find_all(BLOCK_TAGS - {"br"}):
        el.insert(0, NavigableString("\n"))
        el.append(NavigableString("\n"))
    raw = root.get_text("")
    lines, prev = [], None
    for line in raw.splitlines():
        line = re.sub(r"[ \t\u00a0]+", " ", line).strip()
        if line in ("-", ""):
            if line == "" and lines and lines[-1] != "":
                lines.append("")
            continue
        if line != prev:
            lines.append(line)
        prev = line
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines))
    text = re.sub(r"(?m)^(- [^\n]*)\n\n(?=- )", r"\1\n", text)  # keep list items tight
    return text.strip(), headings


def extract_page(html: str, url: str) -> PageContent:
    soup = BeautifulSoup(html, "lxml")
    jsonld = _jsonld(soup)
    info = extract_contact_info(soup, url, jsonld)
    og = soup.find("meta", property="og:title")
    title = (og.get("content") if og and og.get("content") else None) or \
            (soup.title.get_text(strip=True) if soup.title else "") or ""
    text, headings = html_to_text(soup)
    if not title and headings:
        title = headings[0]
    return PageContent(url=url, title=title.strip()[:200], text=text, headings=headings, info=info)


def merge_info(base: dict, extra: dict) -> dict:
    out = dict(base)
    for k, v in extra.items():
        if not v:
            continue
        if isinstance(v, list):
            cur = out.get(k, [])
            if isinstance(v[0], dict):
                names = {c.get("name", "").lower() for c in cur}
                out[k] = cur + [x for x in v if isinstance(x, dict) and x.get("name", "").lower() not in names]
            else:
                out[k] = list(dict.fromkeys(cur + [x for x in v if isinstance(x, str)]))
        elif isinstance(v, dict):
            out[k] = {**{kk: vv for kk, vv in v.items() if vv}, **out.get(k, {})}
        else:
            out.setdefault(k, v)
    return out


def extract_business_info_llm(pages: list[PageContent], hints: dict) -> dict:
    """One Gemini call over the most informative pages; strict JSON back."""
    def priority(p: PageContent) -> int:
        return 0 if re.search(r"contact|about|price|pricing|fee|plan|service|member", p.url, re.I) else 1
    chunks, budget = [], 60000
    for p in sorted(pages, key=priority):
        piece = f"URL: {p.url}\nTITLE: {p.title}\n{prompts.sanitize_untrusted(p.text, 4000)}"
        if budget - len(piece) < 0:
            break
        budget -= len(piece)
        chunks.append(piece)
    if not chunks:
        return {}
    prompt = prompts.EXTRACT_INFO_PROMPT.format(hints=json.dumps(hints, ensure_ascii=False)[:3000],
                                                pages="\n\n---\n\n".join(chunks))
    data = gemini.parse_json_loose(gemini.generate_text(prompt, json_mode=True, temperature=0.0, max_tokens=4096))
    if not isinstance(data, dict):
        return {}
    clean = {}
    for k in ("business_name", "address"):
        if isinstance(data.get(k), str) and data[k].strip():
            clean[k] = data[k].strip()
    for k in ("phones", "emails", "opening_hours", "prices"):
        if isinstance(data.get(k), list):
            clean[k] = [str(x).strip() for x in data[k] if isinstance(x, (str, int)) and str(x).strip()][:60]
    if isinstance(data.get("services"), list):
        clean["services"] = [
            {"name": str(s["name"]).strip(), "description": s.get("description") or "", "price": s.get("price") or ""}
            for s in data["services"] if isinstance(s, dict) and s.get("name")][:80]
    if isinstance(data.get("social_links"), dict):
        clean["social_links"] = {k: v for k, v in data["social_links"].items() if isinstance(v, str) and v}
    return clean


def json_to_text(raw_json: str) -> tuple[str, dict]:
    """Convert structured JSON (e.g. API endpoints, menu arrays, products) to readable text and business info."""
    try:
        data = json.loads(raw_json)
    except Exception:
        return raw_json, {}
    if not data:
        return "", {}
    lines = ["# API / Structured Data"]
    info = {"services": [], "prices": [], "phones": [], "opening_hours": []}
    items = data if isinstance(data, list) else [data]
    for it in items:
        if isinstance(it, dict):
            name = it.get("name") or it.get("title") or it.get("dish") or it.get("label") or ""
            price = it.get("price") or it.get("cost") or it.get("fee") or ""
            desc = it.get("description") or it.get("details") or it.get("desc") or ""
            addr = it.get("address") or it.get("location") or ""
            phones = [str(it[k]) for k in it if "phone" in k.lower() and it[k]]
            hours = it.get("hours") or it.get("timing") or it.get("opening_hours") or ""
            
            parts = []
            if name:
                parts.append(f"**{name}**")
            p_str = ""
            if price:
                p_str = f"₹{price}" if isinstance(price, (int, float)) and "₹" not in str(price) else str(price)
                parts.append(f"Price: {p_str}")
                info["prices"].append(f"{name}: {p_str}" if name else p_str)
            if it.get("category"):
                parts.append(f"Category: {it['category']}")
            if it.get("cuisine"):
                parts.append(f"Cuisine: {it['cuisine']}")
            if "veg" in it:
                parts.append("Pure Veg" if it["veg"] else "Non-Veg")
            if it.get("spice_level"):
                parts.append(f"Spice: {it['spice_level']}")
            if addr:
                parts.append(f"Address: {addr}")
            if phones:
                parts.append(f"Phone: {', '.join(phones)}")
                info["phones"].extend(phones)
            if hours:
                parts.append(f"Hours: {hours}")
                info["opening_hours"].append(hours)
            
            line = "- " + " | ".join(parts) if parts else "- " + json.dumps(it)
            if desc:
                line += f"\n  Description: {desc}"
            lines.append(line)
            if name:
                info["services"].append({"name": str(name), "price": p_str, "description": str(desc)})
        else:
            lines.append(f"- {it}")
    return "\n".join(lines), {k: v for k, v in info.items() if v}


def info_to_text(info: dict, business_name: str = "") -> str:
    lines = [f"# Business information{' — ' + business_name if business_name else ''}"]
    if info.get("address"):
        lines.append(f"Address: {info['address']}")
    if info.get("phones"):
        lines.append("Phone: " + ", ".join(info["phones"]))
    if info.get("emails"):
        lines.append("Email: " + ", ".join(info["emails"]))
    if info.get("opening_hours"):
        lines.append("Opening hours:\n" + "\n".join(f"- {h}" for h in info["opening_hours"]))
    if info.get("services"):
        lines.append("Services:\n" + "\n".join(
            "- " + s["name"] + (f": {s['description']}" if s.get("description") else "") +
            (f" (Price: {s['price']})" if s.get("price") else "") for s in info["services"]))
    if info.get("prices"):
        lines.append("Prices:\n" + "\n".join(f"- {p}" for p in info["prices"][:20]))
    if info.get("social_links"):
        lines.append("Social: " + ", ".join(f"{k}: {v}" for k, v in info["social_links"].items()))
    return "\n\n".join(lines) if len(lines) > 1 else ""
