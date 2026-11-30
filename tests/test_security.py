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
