"""Polite, same-domain crawler: robots.txt, sitemap-first discovery, rate limit, SSRF guard."""
import importlib.util
import ipaddress
import logging
import re
import socket
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Iterator
from urllib import robotparser
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

import httpx
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

MAX_HTML_BYTES = 3 * 1024 * 1024
SKIP_EXT = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".ico", ".bmp", ".css", ".js", ".json", ".xml",
    ".zip", ".rar", ".gz", ".mp4", ".mp3", ".avi", ".mov", ".wav", ".woff", ".woff2", ".ttf", ".eot",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".apk", ".exe", ".dmg",
}
SKIP_PATH_RE = re.compile(
    r"(login|log-in|signin|sign-in|signup|sign-up|register|wp-admin|wp-login|logout|my-account|"
    r"/account|/cart|/checkout|password|/feed/?$|/tag/|/author/|/cdn-cgi/|replytocom)", re.I)
PRIORITY_RE = re.compile(
    r"(contact|about|price|pricing|fee|plan|member|service|faq|location|timing|hours|class|course|"
    r"admission|program|package|trainer|doctor|treatment|property|listing)", re.I)
TRACKING_PARAMS = {"fbclid", "gclid", "ref", "mc_cid", "mc_eid", "igshid"}


class BlockedURL(Exception):
    pass


def assert_public_url(url: str) -> None:
    """SSRF guard: only http(s) to publicly routable addresses."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise BlockedURL(f"Unsupported URL: {url}")
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80))
    except socket.gaierror as e:
        raise BlockedURL(f"Cannot resolve {p.hostname}") from e
    for info in infos:
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise BlockedURL(f"{p.hostname} resolves to a non-public address")


def normalize_url(url: str, base: str | None = None, strip_trailing_slash: bool = True) -> str | None:
    try:
        u = urljoin(base, url) if base else url
        p = urlparse(u.strip())
    except ValueError:
        return None
    if p.scheme not in ("http", "https") or not p.netloc:
        return None
    host = p.hostname.lower() if p.hostname else ""
    port = f":{p.port}" if p.port and p.port not in (80, 443) else ""
    q = sorted((k, v) for k, v in parse_qsl(p.query) if k not in TRACKING_PARAMS and not k.startswith("utm_"))
    path = p.path or "/"
    if strip_trailing_slash and len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    return urlunparse((p.scheme, host + port, path, "", urlencode(q), ""))


def _host_key(url: str) -> str:
    h = (urlparse(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


@dataclass
class FetchedPage:
    url: str
    kind: str  # html | pdf
    depth: int
    html: str = ""
    data: bytes = b""


@dataclass
class Crawler:
    start_urls: list[str]
    max_pages: int = 30
    max_depth: int = 2
    delay: float = 0.7
    user_agent: str = "BizBotCrawler/1.0"
    client: httpx.Client | None = None
    respect_robots: bool = True
    use_playwright: bool = False
    fetch_pdfs: bool = True
    max_pdf_bytes: int = 8 * 1024 * 1024
    check_ssrf: bool = True
    sleep: Callable[[float], None] = time.sleep
    errors: list[str] = field(default_factory=list)
    pages_found: int = 0
    _robots: dict = field(default_factory=dict)
    _last_request: float = 0.0
    _warned_pw: bool = False

    # ---------- HTTP plumbing ----------
    def _client(self) -> httpx.Client:
        if self.client is None:
            self.client = httpx.Client(timeout=15, follow_redirects=False,
                                       headers={"User-Agent": self.user_agent})
        return self.client

    def _throttle(self, extra_delay: float = 0.0) -> None:
        wait = max(self.delay, extra_delay) - (time.monotonic() - self._last_request)
        if wait > 0:
            self.sleep(wait)
        self._last_request = time.monotonic()

    def _get(self, url: str, limit: int, extra_delay: float = 0.0):
        """GET with manual redirect handling so every hop is SSRF-checked and domain-checked."""
        allowed = {_host_key(u) for u in self.start_urls}
        current = url
        for _ in range(5):
            if self.check_ssrf:
                assert_public_url(current)
            self._throttle(extra_delay)
            with self._client().stream("GET", current, headers={"User-Agent": self.user_agent}) as r:
                if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                    nxt = normalize_url(r.headers["location"], current, strip_trailing_slash=False)
                    if not nxt or _host_key(nxt) not in allowed:
                        raise BlockedURL(f"Redirect to another domain: {r.headers['location']}")
                    if nxt == current:
                        raise BlockedURL(f"Self-redirect loop: {current}")
                    current = nxt
                    continue
                clen = int(r.headers.get("content-length") or 0)
                if clen > limit:
                    raise BlockedURL(f"Too large ({clen // 1024} KB)")
                buf = bytearray()
                for part in r.iter_bytes():
                    buf += part
                    if len(buf) > limit:
                        raise BlockedURL("Too large")
                ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
                charset = re.search(r"charset=([\w-]+)", r.headers.get("content-type", ""))
                return current, r.status_code, ctype, bytes(buf), (charset.group(1) if charset else "utf-8")
        raise BlockedURL("Too many redirects")

    # ---------- robots + sitemaps ----------
    def _robots_for(self, url: str):
        p = urlparse(url)
        origin = f"{p.scheme}://{p.netloc}"
        if origin in self._robots:
            return self._robots[origin]
        rp = robotparser.RobotFileParser()
        try:
            _, status, _, body, enc = self._get(origin + "/robots.txt", 512 * 1024)
            if status == 200:
                rp.parse(body.decode(enc, "replace").splitlines())
            elif 400 <= status < 500:
                rp.parse([])  # no robots.txt => everything allowed
            else:
                rp.parse(["User-agent: *", "Disallow: /"])
                self.errors.append(f"robots.txt returned {status}; skipping {origin} to be safe")
        except (BlockedURL, httpx.HTTPError) as e:
            rp.parse(["User-agent: *", "Disallow: /"])
            self.errors.append(f"Could not read robots.txt for {origin}: {e}")
        self._robots[origin] = rp
        return rp

    def can_fetch(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        return self._robots_for(url).can_fetch(self.user_agent, url)

    def _crawl_delay(self, url: str) -> float:
        if not self.respect_robots:
            return 0.0
        d = self._robots_for(url).crawl_delay(self.user_agent)
        return min(float(d), 5.0) if d else 0.0

    def _sitemap_urls(self, start_url: str, limit: int = 500) -> list[str]:
        p = urlparse(start_url)
        origin = f"{p.scheme}://{p.netloc}"
        candidates = []
        if self.respect_robots:
            candidates += list(self._robots_for(start_url).site_maps() or [])
        candidates.append(origin + "/sitemap.xml")
        seen, urls, queue = set(), [], deque((c, 0) for c in dict.fromkeys(candidates))
        while queue and len(urls) < limit and len(seen) < 12:
            sm, depth = queue.popleft()
            sm = normalize_url(sm)
            if not sm or sm in seen or _host_key(sm) != _host_key(start_url):
                continue
            seen.add(sm)
            try:
                _, status, _, body, enc = self._get(sm, 5 * 1024 * 1024)
            except (BlockedURL, httpx.HTTPError):
                continue
            if status != 200:
                continue
            soup = BeautifulSoup(body.decode(enc, "replace"), "xml")
            locs = [l.get_text(strip=True) for l in soup.find_all("loc")]
            if soup.find("sitemapindex") and depth < 2:
                queue.extend((l, depth + 1) for l in locs[:10])
            else:
                urls.extend(locs)
        return urls[:limit]

    # ---------- filters ----------
    def _allowed_url(self, url: str, hosts: set[str]) -> bool:
        p = urlparse(url)
        if _host_key(url) not in hosts:
            return False
        ext = "." + p.path.rsplit(".", 1)[-1].lower() if "." in p.path.rsplit("/", 1)[-1] else ""
        if ext == ".pdf":
            return self.fetch_pdfs
        if ext in SKIP_EXT or SKIP_PATH_RE.search(p.path) or len(parse_qsl(p.query)) > 2:
            return False
        return True

    @staticmethod
    def _is_login_page(soup: BeautifulSoup) -> bool:
        return soup.find("input", attrs={"type": "password"}) is not None

    def _render_js(self, url: str) -> str | None:
        if importlib.util.find_spec("playwright") is None:
            if not self._warned_pw:
                self.errors.append("Playwright is not installed; JS-rendered pages may be incomplete")
                self._warned_pw = True
            return None
        from playwright.sync_api import sync_playwright  # optional dependency
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = browser.new_page(user_agent=self.user_agent)
                try:
                    page.goto(url, wait_until="networkidle", timeout=30000)
                except Exception:
                    page.goto(url, wait_until="domcontentloaded", timeout=15000)
                    page.wait_for_timeout(4000)
                return page.content()
            finally:
                browser.close()

    def _discover_spa_data(self, page_url: str, soup: BeautifulSoup) -> str:
        """Lightweight SPA discovery: inspects scripts on dynamic pages to fetch REST/JSON data without a browser."""
        scripts = [urljoin(page_url, s["src"]) for s in soup.find_all("script", src=True)
                   if any(k in s.get("src", "") for k in ("/chunks/", "/static/", "/assets/", "/_next/"))]
        if not scripts:
            return ""
        api_bases, api_paths = set(), set()
        for s_url in scripts[:8]:
            try:
                _, s_status, _, s_body, s_enc = self._get(s_url, 1024 * 1024)
                if s_status != 200:
                    continue
                st = s_body.decode(s_enc, "replace")
                for base in re.findall(r"https?://[a-zA-Z0-9.-]+(?:\.onrender\.com|\.fly\.dev|\.railway\.app)", st):
                    api_bases.add(base.rstrip("/"))
                for path in re.findall(r"['\"`](/(?:menu|branches|items|products|catalog|dishes|services|pricing|events))['\"`]", st):
                    api_paths.add(path)
            except Exception:
                continue
        if not api_bases or not api_paths:
            return ""
        discovered = []
        for base in api_bases:
            for path in api_paths:
                target_api = base + path
                try:
                    if self.check_ssrf:
                        assert_public_url(target_api)
                    _, status, ctype, b_body, b_enc = self._get(target_api, 2 * 1024 * 1024)
                    if status == 200 and "json" in ctype:
                        from app.services.extractor import json_to_text
                        txt, _ = json_to_text(b_body.decode(b_enc, "replace"))
                        if txt:
                            discovered.append(txt)
                except Exception:
                    continue
        return "\n\n".join(discovered)

    # ---------- main loop ----------
    def crawl(self) -> Iterator[FetchedPage]:
        starts = [u for u in (normalize_url(s) for s in self.start_urls) if u]
        self.start_urls = starts
        hosts = {_host_key(u) for u in starts}
        queue: deque[tuple[str, int]] = deque()
        follow_links = True
        for s in starts:
            if self.respect_robots and not self.can_fetch(s):
                self.errors.append(f"Blocked by robots.txt: {s}")
                continue
            sm = [u for u in (normalize_url(x) for x in self._sitemap_urls(s)) if u]
            sm = [u for u in sm if self._allowed_url(u, hosts)]
            queue.append((s, 0))
            if sm:
                follow_links = False  # sitemap found: trust it instead of link-walking
                sm.sort(key=lambda u: (not PRIORITY_RE.search(urlparse(u).path), u.count("/"), u))
                queue.extend((u, 1) for u in sm[: self.max_pages * 2])
        seen: set[str] = set()
        fetched = 0
        while queue and fetched < self.max_pages:
            url, depth = queue.popleft()
            if url in seen:
                continue
            seen.add(url)
            self.pages_found = len(seen) + len(queue)
            if self.respect_robots and not self.can_fetch(url):
                self.errors.append(f"Blocked by robots.txt: {url}")
                continue
            is_pdf = urlparse(url).path.lower().endswith(".pdf")
            try:
                final, status, ctype, body, enc = self._get(
                    url, self.max_pdf_bytes if is_pdf else MAX_HTML_BYTES, self._crawl_delay(url))
            except (BlockedURL, httpx.HTTPError) as e:
                self.errors.append(f"{url}: {e}")
                continue
            if status != 200:
                self.errors.append(f"{url}: HTTP {status}")
                continue
            if final != url:
                if final in seen:
                    continue
                seen.add(final)
            if ctype == "application/pdf":
                if self.fetch_pdfs:
                    fetched += 1
                    yield FetchedPage(final, "pdf", depth, data=body)
                continue
            if ctype == "application/json" or (ctype.startswith("application/") and "json" in ctype):
                fetched += 1
                yield FetchedPage(final, "json", depth, html=body.decode(enc, "replace"))
                continue
            if ctype not in ("text/html", "application/xhtml+xml", ""):
                continue
            html = body.decode(enc, "replace")
            soup = BeautifulSoup(html, "lxml")
            if self._is_login_page(soup):
                self.errors.append(f"{url}: skipped (login page)")
                continue
            visible = len(soup.get_text(" ", strip=True))
            is_dynamic = (visible < 350 or
                          bool(re.search(r"loading\s+[\w\s]+…|skeleton|id=[\"'](?:__next|root|app)[\"']", html, re.I)))
            if is_dynamic:
                if self.use_playwright:
                    rendered = self._render_js(final)
                    if rendered:
                        html, soup = rendered, BeautifulSoup(rendered, "lxml")
                else:
                    discovered = self._discover_spa_data(final, soup)
                    if discovered:
                        html = html + "\n\n<section id='auto-spa-data'>\n" + discovered + "\n</section>"
                        soup = BeautifulSoup(html, "lxml")
            fetched += 1
            yield FetchedPage(final, "html", depth, html=html)
            if follow_links and depth < self.max_depth:
                for a in soup.find_all("a", href=True):
                    nxt = normalize_url(a["href"], final)
                    if nxt and nxt not in seen and self._allowed_url(nxt, hosts):
                        queue.append((nxt, depth + 1))
        self.pages_found = max(self.pages_found, fetched)
