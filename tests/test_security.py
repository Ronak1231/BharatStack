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
