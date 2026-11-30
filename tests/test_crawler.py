import httpx
import pytest

from app.services.crawler import BlockedURL, Crawler, assert_public_url, normalize_url

PAGE = "<html><head><title>{t}</title></head><body><main><h1>{t}</h1><p>{body}</p>{links}</main></body></html>"
LONG = "Lorem ipsum dolor sit amet, consectetur adipiscing elit. " * 8


def page(title, links=()):
    return PAGE.format(t=title, body=LONG, links="".join(f'<a href="{l}">x</a>' for l in links))


def make_site(routes: dict, hits: list | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path + (f"?{request.url.query.decode()}" if request.url.query else "")
        if hits is not None:
            hits.append(path)
        host = request.url.host
        if host != "fitzone.test":
            return httpx.Response(200, text="OTHER DOMAIN", headers={"content-type": "text/html"})
        if path in routes:
            r = routes[path]
            if isinstance(r, httpx.Response):
                return r
            ctype, body = r if isinstance(r, tuple) else ("text/html", r)
            return httpx.Response(200, content=body if isinstance(body, bytes) else body.encode(),
                                  headers={"content-type": ctype})
        return httpx.Response(404)
    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)


def run(routes, hits=None, **kw):
    kw.setdefault("delay", 0)
    kw.setdefault("check_ssrf", False)
    c = Crawler(start_urls=["https://fitzone.test/"], client=make_site(routes, hits), **kw)
    return c, [p.url for p in c.crawl()]


def test_follows_internal_links_only_and_respects_depth():
    routes = {"/": page("Home", ["/about", "https://other.test/x", "/deep1", "mailto:a@b.com"]),
              "/about": page("About"), "/deep1": page("D1", ["/deep2"]), "/deep2": page("D2", ["/deep3"]),
              "/deep3": page("D3"), "/robots.txt": "", }
    c, urls = run(routes, max_depth=2)
    assert "https://fitzone.test/about" in urls and "https://fitzone.test/deep2" in urls
    assert "https://fitzone.test/deep3" not in urls  # depth 3
    assert not any("other.test" in u for u in urls)


def test_respects_robots_txt():
    routes = {"/robots.txt": "User-agent: *\nDisallow: /private\n", "/": page("Home", ["/private/x", "/ok"]),
              "/private/x": page("Secret"), "/ok": page("OK")}
    c, urls = run(routes)
    assert "https://fitzone.test/ok" in urls and not any("private" in u for u in urls)
    assert any("robots" in e.lower() for e in c.errors)


def test_sitemap_first_prioritises_useful_pages_and_limits_pages():
    sitemap = ('<urlset>' + "".join(f"<url><loc>https://fitzone.test/{p}</loc></url>"
                                    for p in ["blog/a", "blog/b", "blog/c", "pricing", "contact", "login"]) + "</urlset>")
    routes = {"/sitemap.xml": ("application/xml", sitemap), "/robots.txt": "", "/": page("Home", ["/unlinked"]),
              **{f"/{p}": page(p) for p in ["blog/a", "blog/b", "blog/c", "pricing", "contact", "login", "unlinked"]}}
    c, urls = run(routes, max_pages=3)
    assert urls[0] == "https://fitzone.test/"
    assert set(urls[1:]) == {"https://fitzone.test/pricing", "https://fitzone.test/contact"}  # login skipped, blog deprioritised
    assert "https://fitzone.test/unlinked" not in urls  # sitemap present => links not walked


def test_skips_images_login_pages_and_duplicate_urls():
    routes = {"/robots.txt": "", "/": page("Home", ["/a.jpg", "/login", "/about", "/about/", "/about#x", "/about?utm_source=x", "/secure"]),
              "/about": page("About"),
              "/secure": "<html><body><form><input type='password'></form>" + LONG + "</body></html>"}
    hits = []
    c, urls = run(routes, hits)
    assert urls.count("https://fitzone.test/about") == 1
    assert hits.count("/about") == 1
    assert "/a.jpg" not in hits and "/login" not in hits
    assert "https://fitzone.test/secure" not in urls and any("login page" in e for e in c.errors)


def test_pdf_ingested_but_oversized_pdf_skipped():
    routes = {"/robots.txt": "", "/": page("Home", ["/prices.pdf", "/huge.pdf"]),
              "/prices.pdf": ("application/pdf", b"%PDF-1.4 tiny"),
              "/huge.pdf": httpx.Response(200, content=b"x" * 2000, headers={"content-type": "application/pdf", "content-length": "99999999"})}
    pages = list(Crawler(start_urls=["https://fitzone.test/"], client=make_site(routes), delay=0, check_ssrf=False).crawl())
    assert [p.kind for p in pages] == ["html", "pdf"]
    c, _ = run(routes)
    assert any("Too large" in e for e in c.errors)


def test_no_pdfs_when_disabled():
    routes = {"/robots.txt": "", "/": page("Home", ["/prices.pdf"]), "/prices.pdf": ("application/pdf", b"%PDF")}
    _, urls = run(routes, fetch_pdfs=False)
    assert urls == ["https://fitzone.test/"]


def test_redirect_to_other_domain_is_blocked():
    routes = {"/robots.txt": "", "/": page("Home", ["/go"]),
              "/go": httpx.Response(302, headers={"location": "https://evil.test/x"})}
    c, urls = run(routes)
    assert urls == ["https://fitzone.test/"] and any("another domain" in e for e in c.errors)


def test_rate_limit_waits_between_requests():
    sleeps = []
    routes = {"/robots.txt": "", "/": page("Home", ["/a", "/b"]), "/a": page("A"), "/b": page("B")}
    c = Crawler(start_urls=["https://fitzone.test/"], client=make_site(routes), delay=0.7, check_ssrf=False,
                sleep=sleeps.append)
    list(c.crawl())
    assert sleeps and all(0 < s <= 0.7 for s in sleeps)


def test_robots_crawl_delay_is_honoured():
    sleeps = []
    routes = {"/robots.txt": "User-agent: *\nCrawl-delay: 2\n", "/": page("Home", ["/a"]), "/a": page("A")}
    c = Crawler(start_urls=["https://fitzone.test/"], client=make_site(routes), delay=0.5, check_ssrf=False,
                sleep=sleeps.append)
    list(c.crawl())
    assert max(sleeps) > 1.0


def test_ssrf_guard_blocks_private_targets():
    for bad in ("http://127.0.0.1/", "http://localhost:8000/", "http://169.254.169.254/latest/meta-data", "ftp://x.com"):
        with pytest.raises(BlockedURL):
            assert_public_url(bad)


def test_normalize_url():
    assert normalize_url("HTTPS://Example.com/a/?utm_source=x&b=2&a=1#frag") == "https://example.com/a?a=1&b=2"
    assert normalize_url("/x", "https://e.com/y/") == "https://e.com/x"
    assert normalize_url("javascript:void(0)") is None
