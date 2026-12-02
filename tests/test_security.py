import pytest
from pydantic import ValidationError

from app import main as app_main
from app.routes.auth import LoginIn
from app.security import hash_password, verify_password


def test_bcrypt_passwords_are_not_silently_truncated():
    valid_hash = hash_password("a" * 72)
    with pytest.raises(ValueError):
        hash_password("a" * 73)
    assert not verify_password("a" * 73, valid_hash)


def test_login_password_limit_counts_utf8_bytes():
    with pytest.raises(ValidationError):
        LoginIn(email="user@example.com", password="🙂" * 20)


def test_dashboard_cors_requires_exact_allowlist(monkeypatch):
    monkeypatch.setattr(app_main.settings, "dashboard_origins", "https://dashboard.example, http://localhost:3000")
    assert app_main._is_allowed_origin("https://dashboard.example")
    assert app_main._is_allowed_origin("http://localhost:3000")
    assert not app_main._is_allowed_origin("https://untrusted-preview.vercel.app")
    assert not app_main._is_allowed_origin("*")


def test_public_demo_and_static_routes():
    from fastapi.testclient import TestClient

    c = TestClient(app_main.app)
    assert c.get("/health").json() == {"status": "ok"}
    assert "Allow: /" in c.get("/robots.txt").text
    for path in ("/demo", "/demo.html", "/widget/demo.html"):
        r = c.get(path)
        assert r.status_code == 200
        assert "Tandoor &amp; Table" in r.text
    assert c.get("/widget.js").status_code == 200
    assert c.get("/dashboard/config.js").status_code == 200
    cors = c.options("/api/demo-config", headers={
        "Origin": "https://example.com",
        "Access-Control-Request-Method": "GET",
    })
    assert cors.headers.get("access-control-allow-origin") == "*"


def test_reviewer_redaction_and_editor_guard():
    from types import SimpleNamespace
    from fastapi import HTTPException

    from app.routes.admin import tenant_out
    from app.routes.deps import require_editor

    fake_tenant = SimpleNamespace(
        id="t1", slug="tandoor-demo", name="Tandoor & Table", business_type="other",
        api_key="tk_secret_widget_key", bot_name="Bot", greeting="Hi", tone="friendly",
        brand_color="#d97706", working_hours={}, timezone="Asia/Kolkata",
        owner_email="owner@example.com", allowed_domains=[], whatsapp_phone_number_id="PN1",
        whatsapp_token_enc="enc", consent_scraping=True, consent_note="", max_pages=30,
        max_depth=2, use_playwright=False, crawl_pdfs=True, auto_rescrape=True,
        business_info={"business_name": "Tandoor"}, last_crawled_at=None, is_active=True, created_at=None,
    )
    redacted = tenant_out(fake_tenant, redact_secrets=True)
    assert redacted["api_key"] is None and redacted["api_key_redacted"] is True
    assert redacted["owner_email"] == "" and redacted["whatsapp_phone_number_id"] is None
    assert redacted["has_whatsapp_token"] is False

    full = tenant_out(fake_tenant, redact_secrets=False)
    assert full["api_key"] == "tk_secret_widget_key" and full["api_key_redacted"] is False

    with pytest.raises(HTTPException) as exc:
        require_editor(SimpleNamespace(role="reviewer"))
    assert exc.value.status_code == 403
    assert require_editor(SimpleNamespace(role="tenant_admin")).role == "tenant_admin"


def test_extract_preview_allows_reviewer_without_db_writes(monkeypatch):
    from types import SimpleNamespace
    from fastapi.testclient import TestClient

    from app.routes import admin as admin_routes
    from app.routes.deps import tenant_ctx
    from app.services.crawler import FetchedPage

    fake_t = SimpleNamespace(id="t1", slug="tandoor-demo", name="Tandoor & Table")
    app_main.app.dependency_overrides[tenant_ctx] = lambda: fake_t

    class FakeCrawler:
        def __init__(self, *a, **kw):
            self.errors = []

        def crawl(self):
            yield FetchedPage(
                url="https://example.com/menu", kind="html", depth=0,
                html="<html><head><title>Menu</title></head><body><h1>Paneer</h1><p>Paneer Butter Masala Rs 220. Rich tomato and cashew gravy, Jain option available.</p></body></html>",
            )

    monkeypatch.setattr(admin_routes, "Crawler", FakeCrawler)
    try:
        r = TestClient(app_main.app).post("/api/extract-preview", json={"url": "https://example.com/menu"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["persisted"] is False
        assert body["title"] == "Menu"
        assert body["chunks_count"] >= 1
        assert "Paneer Butter Masala" in body["text_preview"]
    finally:
        app_main.app.dependency_overrides.clear()
