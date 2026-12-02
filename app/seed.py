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


TANDOOR_NOTE = """# Tandoor & Table — Pure Vegetarian Fine Dining & Banquets (Pune)
Tandoor & Table is a 100% Pure Vegetarian North Indian & Mughlai restaurant chain with 5 branches across Pune.
Open daily from 11:30 AM to 11:30 PM (Monday to Sunday). Email: reservations@tandoorandtable.in.

## Menu & Dish Prices
- Paneer Butter Masala: Rs 220 (rich tomato and cashew gravy; available in Jain preparation on request)
- Dal Makhani: Rs 195 (24-hour slow-cooked black lentils with cream)
- Subz Dum Biryani: Rs 240 (aromatic basmati rice with vegetables, served with raita)
- Butter Naan: Rs 45 (clay tandoor flatbread with pure butter; pairs best with Paneer Butter Masala and Dal Makhani)
- Garlic Naan: Rs 65
- The Royal Thali: Rs 350 to Rs 450 (3 specialty curries, Dal Makhani, assorted tandoori breads, jeera rice, papad, raita, and hot gulab jamun; Jain Royal Thali is Rs 350)
- Chef's Dinner Recommendations: Paneer Butter Masala (Rs 220), Dal Makhani (Rs 195), Garlic Naan (Rs 65), or The Royal Thali (Rs 350 - Rs 450).

## 5 Branches in Pune & Contact Numbers
1. FC Road (Flagship): 14 FC Road, Shivajinagar, Pune 411004 | Phone: +91 20 2555 0101
2. Kothrud: Near Karve Statue, Kothrud, Pune 411038 | Phone: +91 20 2555 0102
3. Baner: High Street, Baner Road, Pune 411045 | Phone: +91 20 2555 0103
4. Viman Nagar: Phoenix Marketcity Annex, Pune 411014 | Phone: +91 20 2555 0104
5. Wakad: Datta Mandir Road, Wakad, Pune 411057 | Phone: +91 20 2555 0105
Parking and wheelchair access are available at all 5 branches.

## Jain & Dietary Options
We serve authentic Jain food strictly without onion, garlic, or root vegetables, prepared using dedicated separate utensils and cooking area.

## Banquet Halls & Packages
- Silver Banquet Package: Capacity 40 to 80 guests, includes 2 starters, 3 mains, assorted breads, and dessert at Rs 499 per plate.
- Gold Banquet Package: Capacity 80 to 200 guests, includes 4 starters, 4 mains, live chaat counter, and dessert at Rs 699 per plate.
"""


TANDOOR_INFO = {
    "business_name": "Tandoor & Table",
    "address": "14 FC Road, Shivajinagar, Pune 411004 (+ Kothrud, Baner, Viman Nagar, Wakad)",
    "phones": ["+91 20 2555 0101", "+91 20 2555 0102", "+91 20 2555 0103", "+91 20 2555 0104", "+91 20 2555 0105"],
    "emails": ["reservations@tandoorandtable.in"],
    "opening_hours": ["Mon-Sun 11:30 AM - 11:30 PM"],
    "services": [
        {"name": "Paneer Butter Masala", "price": "₹220"},
        {"name": "Dal Makhani", "price": "₹195"},
        {"name": "The Royal Thali", "price": "₹350 - ₹450"},
        {"name": "Silver Banquet Package (40-80 guests)", "price": "₹499/plate"},
        {"name": "Gold Banquet Package (80-200 guests)", "price": "₹699/plate"},
    ],
}


def seed_tandoor_demo(with_knowledge: bool = True) -> dict:
    """Idempotent seed for the live sample restaurant site (/demo.html)."""
    with SessionLocal() as db:
        t = db.scalar(select(Tenant).where(Tenant.slug == "tandoor-demo"))
        created = t is None
        if created:
            t = Tenant(
                slug="tandoor-demo", name="Tandoor & Table", business_type="other", api_key=generate_api_key(),
                bot_name="Tandoor & Table Assistant",
                greeting="Namaste! Welcome to Tandoor & Table. Ask me about our pure veg menu, Jain options, Pune branches, or banquet halls!",
                tone="warm, hospitable, and concise", brand_color="#d97706", timezone="Asia/Kolkata",
                owner_email="reservations@tandoorandtable.in", consent_scraping=True, consent_at=utcnow(),
                consent_note="Built-in sample demo site",
                business_info=TANDOOR_INFO,
                working_hours={d: "11:30-23:30" for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")})
            db.add(t)
            db.commit()
            db.refresh(t)
        elif not t.business_info:
            t.business_info = TANDOOR_INFO
            db.commit()
        knowledge = False
        if with_knowledge:
            try:
                src_url = "note:Tandoor & Table menu & info"
                if not db.scalar(select(Source).where(Source.tenant_id == t.id, Source.url == src_url)):
                    s = Source(tenant_id=t.id, type="file", name="Tandoor & Table sample guide", url=src_url, status="ok")
                    db.add(s)
                    db.flush()
                    embedder.index_document(db, t.id, s.id, s.url, "Tandoor & Table", TANDOOR_NOTE, kind="file")
                    faqs = [
                        ("Do you serve Jain food without onion and garlic?",
                         "Yes! We have a dedicated Jain kitchen with separate utensils and prepare dishes strictly without onion, garlic, or root vegetables."),
                        ("What are your banquet hall capacities and package prices?",
                         "We offer Silver (40–80 guests, ₹499/plate) and Gold (80–200 guests, ₹699/plate) banquet packages."),
                    ]
                    for q, a in faqs:
                        f = FAQ(tenant_id=t.id, question=q, answer=a, origin="manual", status="published")
                        db.add(f)
                        db.flush()
                        embedder.sync_faq_chunk(db, f)
                knowledge = True
            except gemini.GeminiUnavailable as e:
                db.rollback()
                print(f"Skipped Tandoor sample knowledge (Gemini unavailable): {e}")
        return {"created": created, "slug": t.slug, "api_key": t.api_key, "knowledge_loaded": knowledge}


def ensure_reviewer_user(email: str, password: str, tenant_slug: str = "tandoor-demo") -> dict:
    """Create or ensure a read-only hackathon reviewer user pinned to the given tenant."""
    email_norm = email.strip().lower()
    with SessionLocal() as db:
        t = db.scalar(select(Tenant).where(Tenant.slug == tenant_slug))
        if not t:
            return {"created": False, "reason": f"Tenant '{tenant_slug}' not found"}
        existing = db.scalar(select(User).where(User.email == email_norm))
        if existing:
            return {"created": False, "email": email_norm, "role": existing.role, "tenant_slug": tenant_slug}
        db.add(User(email=email_norm, password_hash=hash_password(password), role="reviewer", tenant_id=t.id))
        db.commit()
        return {"created": True, "email": email_norm, "role": "reviewer", "tenant_slug": tenant_slug}
