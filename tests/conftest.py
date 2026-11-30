import hashlib
import json
import math
import os
import re

os.environ.setdefault("DATABASE_URL", os.environ.get("TEST_DATABASE_URL", "postgresql://bot:bot@localhost:5432/botdb"))
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough-32b"
os.environ["GEMINI_API_KEY"] = "test-key"
os.environ["CRON_SECRET"] = "cron-test"
os.environ["WHATSAPP_VERIFY_TOKEN"] = "verify-me"
os.environ["WHATSAPP_APP_SECRET"] = "app-secret"
os.environ["CHAT_RATE_LIMIT_PER_MIN"] = "1000"

import pytest
from sqlalchemy import text

from app.config import get_settings
from app.db import SessionLocal, engine
from app.services import gemini

DIM = get_settings().embed_dim
WORD_RE = re.compile(r"[a-z0-9₹]+")


def fake_embed(texts, task_type="RETRIEVAL_DOCUMENT"):
    """Deterministic bag-of-words embedding: texts sharing words are close, so retrieval is testable offline."""
    out = []
    for t in texts:
        v = [0.0] * DIM
        for w in WORD_RE.findall(t.lower()):
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % DIM] += 1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        out.append([x / n for x in v])
    return out


def _db_up() -> bool:
    try:
        with engine.connect() as c:
            c.execute(text("SELECT 1 FROM chunks LIMIT 1"))
        return True
    except Exception:
        return False


DB_UP = _db_up()
needs_db = pytest.mark.skipif(not DB_UP, reason="Postgres with migrated schema not available (set TEST_DATABASE_URL)")


@pytest.fixture
def db():
    if not DB_UP:
        pytest.skip("no database")
    with engine.begin() as c:
        c.execute(text("TRUNCATE tenants, users, sources, chunks, crawl_jobs, faqs, conversations, messages, leads "
                       "RESTART IDENTITY CASCADE"))
    with SessionLocal() as s:
        yield s


class FakeLLM:
    def __init__(self):
        self.chat_replies: list[str] = []
        self.calls: list[dict] = []
        self.embed_calls = 0
        self.embedded_texts = 0

    def generate(self, prompt, system="", json_mode=False, **kw):
        self.calls.append({"prompt": prompt, "system": system})
        if "You extract business facts" in prompt:
            return json.dumps({"business_name": "FitZone", "address": "12 MG Road, Pune", "phones": [],
                               "emails": [], "opening_hours": ["Mon-Sat 6am-10pm"],
                               "services": [{"name": "Yoga", "description": "Daily classes", "price": "Rs 500"}],
                               "prices": [], "social_links": {}})
        if "frequently asked questions" in prompt:
            return json.dumps([{"question": "What are the gym timings?", "answer": "Open 6am to 10pm.",
                                "source_url": "https://fitzone.test/"}])
        if self.chat_replies:
            return self.chat_replies.pop(0)
        return json.dumps({"reply": "Sure! How can I help?", "answer_found": True, "intent": "info",
                           "lead": {"name": None, "phone": None, "email": None, "need": None}})

    def embed(self, texts, task_type="RETRIEVAL_DOCUMENT"):
        self.embed_calls += 1
        self.embedded_texts += len(texts)
        return fake_embed(texts, task_type)


@pytest.fixture
def llm(monkeypatch):
    f = FakeLLM()
    monkeypatch.setattr(gemini, "generate_text", f.generate)
    monkeypatch.setattr(gemini, "embed_texts", f.embed)
    return f


def reply(text, found=True, intent="info", **lead):
    return json.dumps({"reply": text, "answer_found": found, "intent": intent,
                       "lead": {"name": None, "phone": None, "email": None, "need": None, **lead}})
