"""Integration tests: real Postgres + pgvector, fake Gemini."""
import json

from sqlalchemy import select

from app.models import FAQ, Chunk, CrawlJob, Lead, Message, Source, Tenant
from app.security import generate_api_key
from app.services import chat_service, embedder, emailer, ingest, rag
from app.services.crawler import FetchedPage
from tests.conftest import needs_db, reply

pytestmark = needs_db
SENT = []


def make_tenant(db, **kw):
    t = Tenant(slug=kw.pop("slug", "demo"), name="FitZone", business_type="gym", api_key=generate_api_key(),
               owner_email="owner@x.com", consent_scraping=True, **kw)
    db.add(t)
    db.commit()
    return t


DOC1 = ("# Membership\nMonthly membership costs Rs 2000 per month. Quarterly membership costs Rs 5400 and saves money. "
        "The yearly plan costs Rs 18000 and includes two personal training sessions for members.\n\n"
        "# Timings\nThe gym is open Monday to Saturday from 6am to 10pm and on Sunday from 7am to noon every week.")


def test_reembeds_only_changed_chunks(db, llm):
    t = make_tenant(db)
    a = embedder.index_document(db, t.id, None, "https://x.test/p", "P", DOC1)
    assert a["added"] == 2 and llm.embedded_texts == 2
    b = embedder.index_document(db, t.id, None, "https://x.test/p", "P", DOC1)  # unchanged
    assert b == {"added": 0, "reused": 2, "removed": 0} and llm.embedded_texts == 2
    changed = DOC1.replace("Rs 2000", "Rs 2500")
    c = embedder.index_document(db, t.id, None, "https://x.test/p", "P", changed)
    assert c == {"added": 1, "reused": 1, "removed": 1} and llm.embedded_texts == 3
    assert db.query(Chunk).count() == 2


def test_retrieval_is_tenant_scoped_and_ranked(db, llm):
    a, b = make_tenant(db), make_tenant(db, slug="other")
    embedder.index_document(db, a.id, None, "https://a.test/p", "P", DOC1)
    embedder.index_document(db, b.id, None, "https://b.test/p", "P",
                            "# Secret\nOther tenant confidential pricing Rs 99999 monthly membership for members only.")
    got = rag.retrieve(db, a.id, "what are the gym timings on sunday?")
    assert got and got[0].heading == "Timings" and all(r.source_url.startswith("https://a.test") for r in got)


def test_chat_captures_lead_once_and_remembers_context(db, llm, monkeypatch):
    sent = []
    monkeypatch.setattr(emailer, "notify_lead_async", lambda *a: sent.append(a))
    t = make_tenant(db)
    embedder.index_document(db, t.id, None, "https://a.test/p", "Pricing", DOC1)
    llm.chat_replies = [reply("Yearly is Rs 18000. Want to join? What's your name?", intent="buying"),
                        reply("Thanks! And your phone number?", intent="buying", name="Rahul"),
                        reply("Great Rahul, our team will call you.", intent="buying", name="Rahul")]
    r1 = chat_service.handle_message(db, t, "sess-123456", "I want to join the gym, what's the yearly price?")
    assert not r1["lead_captured"] and r1["sources"][0]["url"] == "https://a.test/p"
    r2 = chat_service.handle_message(db, t, "sess-123456", "My name is Rahul Sharma")
    assert not r2["lead_captured"]
    r3 = chat_service.handle_message(db, t, "sess-123456", "9876543210")
    assert r3["lead_captured"]
    lead = db.scalar(select(Lead))
    assert (lead.name, lead.phone, lead.source) == ("Rahul Sharma", "9876543210", "web")
    assert "yearly price" in lead.need and "Customer: 9876543210" in lead.transcript
    assert len(sent) == 1 and sent[0][0] == "owner@x.com"
    chat_service.handle_message(db, t, "sess-123456", "also email me at r@x.com")  # same lead updated, no 2nd email
    assert db.query(Lead).count() == 1 and db.scalar(select(Lead.email)) == "r@x.com" and len(sent) == 1
    # memory: the 4th prompt contains the earlier turns
    assert "customer: I want to join" in llm.calls[-1]["prompt"]


def test_memory_is_limited_to_last_10_messages(db, llm):
    t = make_tenant(db)
    for i in range(8):
        chat_service.handle_message(db, t, "sess-memory1", f"question number {i}")
    chat_service.handle_message(db, t, "sess-memory1", "final question")
    prompt = llm.calls[-1]["prompt"]
    assert "question number 7" in prompt and "question number 2" not in prompt


def test_gemini_outage_gives_friendly_fallback_and_still_captures_contact(db, monkeypatch):
    from app.services import gemini

    def boom(*a, **k):
        raise gemini.GeminiUnavailable("quota")
    monkeypatch.setattr(gemini, "embed_texts", boom)
    monkeypatch.setattr(gemini, "generate_text", boom)
    monkeypatch.setattr(emailer, "notify_lead_async", lambda *a: None)
    t = make_tenant(db)
    r = chat_service.handle_message(db, t, "sess-outage1", "I'm Amit, call me on 9123456789")
    assert "trouble" in r["reply"] and r["lead_captured"]  # regex capture works even with Gemini down


def test_daily_cap_protects_quota(db, llm, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "daily_message_cap_per_tenant", 2)
    t = make_tenant(db)
    for i in range(2):
        chat_service.handle_message(db, t, "sess-cap-0001", f"hello {i}")
    n_calls = len(llm.calls)
    r = chat_service.handle_message(db, t, "sess-cap-0001", "hello again")
    assert "lot of messages" in r["reply"] and len(llm.calls) == n_calls  # no Gemini call made


FIT_HOME = """<html><head><title>FitZone Gym Pune</title><script type="application/ld+json">
{"@type":"HealthClub","name":"FitZone","telephone":"+91 98765 43210","address":"12 MG Road, Pune"}</script></head>
<body><nav><a href="/">x</a></nav><main><h1>FitZone Gym</h1><p>{body}</p><a href="/pricing">Pricing</a></main></body></html>"""
FIT_PRICING = "<html><head><title>Pricing</title></head><body><main><h1>Pricing</h1><p>{p}</p></main></body></html>"
BODY = "We are the best equipped gym in Pune with expert trainers, cardio, weights, yoga and Zumba classes daily. " * 3


class FakeCrawler:
    pages: dict = {}

    def __init__(self, **kw):
        self.errors, self.pages_found = [], 0

    def crawl(self):
        self.pages_found = len(self.pages)
        for url, html in self.pages.items():
            yield FetchedPage(url, "html", 0, html=html)


def test_full_ingest_pipeline(db, llm):
    t = make_tenant(db)
    db.add(Source(tenant_id=t.id, type="website", url="https://fitzone.test/"))
    db.commit()
    FakeCrawler.pages = {"https://fitzone.test/": FIT_HOME.replace("{body}", BODY),
                         "https://fitzone.test/pricing": FIT_PRICING.replace("{p}", "Monthly Rs 2000. Yearly Rs 18000. " * 4),
                         "https://fitzone.test/dup": FIT_PRICING.replace("{p}", "Monthly Rs 2000. Yearly Rs 18000. " * 4)}
    job = ingest.create_job(db, t.id, "manual")
    ingest.run_crawl(job.id, crawler_factory=FakeCrawler)
    db.expire_all()
    job = db.get(CrawlJob, job.id)
    assert job.status == "done" and job.pages_done == 3 and job.faqs_generated == 1, job.errors
    urls = {c.source_url for c in db.scalars(select(Chunk).where(Chunk.kind == "web"))}
    assert urls == {"https://fitzone.test/", "https://fitzone.test/pricing"}  # duplicate content skipped
    t = db.get(Tenant, t.id)
    assert t.business_info["address"] == "12 MG Road, Pune" and t.last_crawled_at
    assert any(s["name"] == "Yoga" for s in t.business_info["services"])
    assert db.scalar(select(Chunk).where(Chunk.kind == "info"))  # info chunk is searchable
    assert db.scalar(select(FAQ.status)) == "draft"  # FAQs wait for admin review
    assert not db.scalar(select(Chunk).where(Chunk.kind == "faq"))
    # second crawl: pricing page changed, /pricing kept, home removed from site => stale chunks pruned
    FakeCrawler.pages = {"https://fitzone.test/pricing": FIT_PRICING.replace("{p}", "Monthly Rs 2500 now. Yearly Rs 20000. " * 4)}
    job2 = ingest.create_job(db, t.id, "schedule", generate_faqs=False)
    before = llm.embedded_texts
    ingest.run_crawl(job2.id, crawler_factory=FakeCrawler)
    db.expire_all()
    j2 = db.get(CrawlJob, job2.id)
    assert j2.status == "done" and j2.chunks_removed >= 1 and j2.faqs_generated == 0
    assert "https://fitzone.test/" not in {c.source_url for c in db.scalars(select(Chunk).where(Chunk.kind == "web"))}
    assert "2500" in db.scalar(select(Chunk.content).where(Chunk.source_url == "https://fitzone.test/pricing"))


def test_crawl_requires_consent_and_records_failure(db, llm):
    t = make_tenant(db)
    t.consent_scraping = False
    db.add(Source(tenant_id=t.id, type="website", url="https://fitzone.test/"))
    db.commit()
    job = ingest.create_job(db, t.id, "manual")
    ingest.run_crawl(job.id, crawler_factory=FakeCrawler)
    db.expire_all()
    j = db.get(CrawlJob, job.id)
    assert j.status == "failed" and "consent" in j.errors[0].lower()


def test_faq_publish_makes_it_searchable(db, llm):
    t = make_tenant(db)
    f = FAQ(tenant_id=t.id, question="Is there a free trial?", answer="Yes, one free day pass with photo ID.")
    db.add(f)
    db.commit()
    assert not rag.retrieve(db, t.id, "free trial") 
    f.status = "published"
    embedder.sync_faq_chunk(db, f)
    got = rag.retrieve(db, t.id, "is there a free trial")
    assert got and got[0].kind == "faq" and "photo ID" in got[0].content
    f.status = "draft"
    embedder.sync_faq_chunk(db, f)
    assert not rag.retrieve(db, t.id, "free trial")
