"""Demo data: a gym tenant with a tenant admin, working hours and (if GEMINI_API_KEY is set) sample knowledge."""
from sqlalchemy import select

from app.db import SessionLocal
from app.models import FAQ, Source, Tenant, User, utcnow
from app.security import generate_api_key, hash_password
from app.services import embedder, gemini, ingest

DEMO_NOTE = """# FitZone Gym — Baner, Pune
FitZone Gym is a fully equipped fitness centre at 12 Baner Road, Pune 411045. Phone: +91 98765 43210.

## Membership plans
- Monthly: Rs 2,000 per month
- Quarterly: Rs 5,400 (save Rs 600)
- Yearly: Rs 18,000 (includes 2 free personal-training sessions)
Joining fee is Rs 500 and is waived on quarterly and yearly plans.

## Timings
Monday to Saturday 6:00 am to 10:00 pm. Sunday 7:00 am to 12:00 noon.

## Facilities
Cardio zone, free weights, functional training area, yoga and Zumba classes, steam room, and certified trainers.
A free 1-day trial pass is available; please carry a photo ID.
"""


def seed_demo(with_knowledge: bool = True) -> dict:
    with SessionLocal() as db:
        t = db.scalar(select(Tenant).where(Tenant.slug == "demo"))
        created = t is None
        if created:
            t = Tenant(
                slug="demo", name="FitZone Gym", business_type="gym", api_key=generate_api_key(),
                bot_name="Zoe", greeting="Hi! I'm Zoe from FitZone Gym. Ask me about plans, timings or book a free trial!",
                tone="energetic, friendly and concise", brand_color="#0f766e", timezone="Asia/Kolkata",
                owner_email="owner@example.com", consent_scraping=True, consent_at=utcnow(),
                consent_note="Demo tenant: test data only",
                working_hours={d: "06:00-22:00" for d in ("mon", "tue", "wed", "thu", "fri", "sat")} | {"sun": "07:00-12:00"})
            db.add(t)
            db.flush()
            db.add(User(email="demo@example.com", password_hash=hash_password("demo12345"),
                        role="tenant_admin", tenant_id=t.id))
            db.commit()
        knowledge = False
        if with_knowledge:
            try:
                if not db.scalar(select(Source).where(Source.tenant_id == t.id, Source.url == "note:FitZone basics")):
                    s = Source(tenant_id=t.id, type="file", name="FitZone basics", url="note:FitZone basics", status="ok")
                    db.add(s)
                    db.flush()
                    embedder.index_document(db, t.id, s.id, s.url, "FitZone basics", DEMO_NOTE, kind="file")
                    f = FAQ(tenant_id=t.id, question="Do you offer a free trial?",
                            answer="Yes, we offer a free 1-day trial pass. Please bring a photo ID.",
                            origin="manual", status="published")
                    db.add(f)
                    db.flush()
                    embedder.sync_faq_chunk(db, f)
                knowledge = True
            except gemini.GeminiUnavailable as e:
                db.rollback()
                print(f"Skipped sample knowledge (Gemini unavailable): {e}")
        return {"created": created, "slug": t.slug, "api_key": t.api_key, "admin_email": "demo@example.com",
                "admin_password": "demo12345" if created else "(unchanged)", "knowledge_loaded": knowledge}
