import csv
import io
import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import (FAQ, Chunk, Conversation, CrawlJob, Lead, Message, Source, Tenant, User, utcnow)
from app.routes.deps import current_user, require_editor, require_super, tenant_ctx
from app.security import encrypt_secret, generate_api_key, hash_password, validate_password
from app.services import chunker, embedder, extractor, gemini, ingest, sources
from app.services.crawler import BlockedURL, Crawler
from app.services.ratelimit import RateLimiter, client_ip, enforce

admin_limiter = RateLimiter(120, 60)
crawl_limiter = RateLimiter(15, 60)


def _limit_admin(request: Request) -> None:
    enforce(admin_limiter, client_ip(request))


router = APIRouter(prefix="/api", tags=["admin"], dependencies=[Depends(_limit_admin)])
HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
STALE_JOB_MINUTES = 30


def tenant_out(t: Tenant, redact_secrets: bool = False) -> dict:
    return {
        "id": t.id, "slug": t.slug, "name": t.name, "business_type": t.business_type,
        "api_key": None if redact_secrets else t.api_key, "api_key_redacted": redact_secrets,
        "bot_name": t.bot_name, "greeting": t.greeting, "tone": t.tone, "brand_color": t.brand_color,
        "working_hours": t.working_hours, "timezone": t.timezone,
        "owner_email": "" if redact_secrets else t.owner_email,
        "allowed_domains": t.allowed_domains,
        "whatsapp_phone_number_id": None if redact_secrets else t.whatsapp_phone_number_id,
        "has_whatsapp_token": False if redact_secrets else bool(t.whatsapp_token_enc),
        "consent_scraping": t.consent_scraping,
        "consent_note": t.consent_note, "max_pages": t.max_pages, "max_depth": t.max_depth,
        "use_playwright": t.use_playwright, "crawl_pdfs": t.crawl_pdfs, "auto_rescrape": t.auto_rescrape,
        "business_info": t.business_info, "last_crawled_at": t.last_crawled_at, "is_active": t.is_active,
        "created_at": t.created_at}


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60] or "tenant"


# ---------------------------------------------------------------- super admin
class TenantCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    slug: str | None = None
    business_type: str = "other"
    owner_email: str = ""
    admin_email: str | None = None
    admin_password: str | None = Field(None, min_length=8, max_length=72)

    @field_validator("admin_password")
    @classmethod
    def password_fits_bcrypt(cls, value: str | None) -> str | None:
        return validate_password(value) if value is not None else None


@router.get("/admin/tenants")
def list_tenants(_=Depends(require_super), db: Session = Depends(get_db)):
    return [tenant_out(t) for t in db.scalars(select(Tenant).order_by(Tenant.created_at.desc()))]


@router.post("/admin/tenants", status_code=201)
def create_tenant(body: TenantCreate, _=Depends(require_super), db: Session = Depends(get_db)):
    t = Tenant(name=body.name, slug=slugify(body.slug or body.name), business_type=body.business_type,
               owner_email=body.owner_email, api_key=generate_api_key(), bot_name=f"{body.name} Assistant")
    db.add(t)
    try:
        db.flush()
        if body.admin_email and body.admin_password:
            db.add(User(email=body.admin_email.strip().lower(), password_hash=hash_password(body.admin_password),
                        role="tenant_admin", tenant_id=t.id))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Slug or admin email already exists")
    return tenant_out(t)


@router.delete("/admin/tenants/{tenant_id}")
def delete_tenant(tenant_id: str, _=Depends(require_super), db: Session = Depends(get_db)):
    t = db.get(Tenant, tenant_id)
    if not t:
        raise HTTPException(404, "Not found")
    db.delete(t)
    db.commit()
    return {"deleted": True}


@router.post("/admin/tenants/{tenant_id}/rotate-key")
def rotate_key(tenant_id: str, _=Depends(require_super), db: Session = Depends(get_db)):
    t = db.get(Tenant, tenant_id)
    if not t:
        raise HTTPException(404, "Not found")
    t.api_key = generate_api_key()
    db.commit()
    return {"api_key": t.api_key}


class UserCreate(BaseModel):
    tenant_id: str
    email: str
    password: str = Field(min_length=8, max_length=72)
    role: str = Field("tenant_admin", pattern="^(tenant_admin|reviewer)$")

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, value: str) -> str:
        return validate_password(value)


@router.get("/admin/users")
def list_users(_=Depends(require_super), db: Session = Depends(get_db)):
    rows = db.scalars(select(User).where(User.role != "super_admin").order_by(User.created_at.desc())).all()
    return [{"id": u.id, "email": u.email, "role": u.role, "tenant_id": u.tenant_id, "created_at": u.created_at}
            for u in rows]


@router.post("/admin/users", status_code=201)
def create_user(body: UserCreate, _=Depends(require_super), db: Session = Depends(get_db)):
    if not db.get(Tenant, body.tenant_id):
        raise HTTPException(404, "Tenant not found")
    try:
        u = User(email=body.email.strip().lower(), password_hash=hash_password(body.password),
                 role=body.role, tenant_id=body.tenant_id)
        db.add(u)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Email already in use")
    return {"id": u.id, "email": u.email, "role": u.role, "tenant_id": u.tenant_id}


@router.delete("/admin/users/{user_id}")
def delete_user(user_id: str, _=Depends(require_super), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u or u.role == "super_admin":
        raise HTTPException(404, "Not found")
    db.delete(u)
    db.commit()
    return {"deleted": True}


# ---------------------------------------------------------------- tenant settings
class TenantUpdate(BaseModel):
    name: str | None = None
    business_type: str | None = None
    bot_name: str | None = Field(None, max_length=80)
    greeting: str | None = Field(None, max_length=500)
    tone: str | None = Field(None, max_length=200)
    brand_color: str | None = None
    working_hours: dict | None = None
    timezone: str | None = None
    owner_email: str | None = None
    allowed_domains: list[str] | None = None
    whatsapp_phone_number_id: str | None = None
    whatsapp_token: str | None = None
    consent_scraping: bool | None = None
    consent_note: str | None = Field(None, max_length=1000)
    max_pages: int | None = Field(None, ge=1, le=100)
    max_depth: int | None = Field(None, ge=0, le=4)
    use_playwright: bool | None = None
    crawl_pdfs: bool | None = None
    auto_rescrape: bool | None = None
    is_active: bool | None = None


@router.get("/tenant")
def get_tenant(user: User = Depends(current_user), t: Tenant = Depends(tenant_ctx)):
    return tenant_out(t, redact_secrets=(user.role == "reviewer"))


@router.patch("/tenant")
def update_tenant(body: TenantUpdate, _=Depends(require_editor), t: Tenant = Depends(tenant_ctx),
                  db: Session = Depends(get_db)):
    data = body.model_dump(exclude_unset=True)
    if "brand_color" in data and not HEX_COLOR.match(data["brand_color"] or ""):
        raise HTTPException(422, "brand_color must look like #0f766e")
    if "timezone" in data:
        from zoneinfo import ZoneInfo
        try:
            ZoneInfo(data["timezone"])
        except Exception:
            raise HTTPException(422, "Unknown timezone (example: Asia/Kolkata)")
    if "whatsapp_token" in data:
        t.whatsapp_token_enc = encrypt_secret(data.pop("whatsapp_token") or "")
    if "whatsapp_phone_number_id" in data:
        data["whatsapp_phone_number_id"] = (data["whatsapp_phone_number_id"] or "").strip() or None
    if data.get("consent_scraping") and not t.consent_scraping:
        t.consent_at = utcnow()
    if "allowed_domains" in data:
        data["allowed_domains"] = [d.strip().lower().replace("https://", "").replace("http://", "").strip("/")
                                   for d in data["allowed_domains"] if d.strip()]
    for k, v in data.items():
        if v is not None or k == "whatsapp_phone_number_id":
            setattr(t, k, v)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "That WhatsApp phone number ID is already used by another tenant")
    return tenant_out(t)


# ---------------------------------------------------------------- sources + crawling
class SourceIn(BaseModel):
    type: str = Field(pattern="^(website|page|gsheet|gdoc)$")
    url: str = Field(min_length=8, max_length=2000)
    name: str = ""


@router.get("/sources")
def list_sources(t: Tenant = Depends(tenant_ctx), db: Session = Depends(get_db)):
    rows = db.scalars(select(Source).where(Source.tenant_id == t.id).order_by(Source.created_at)).all()
    counts = dict(db.execute(select(Chunk.source_id, func.count()).where(Chunk.tenant_id == t.id)
                             .group_by(Chunk.source_id)).all())
    return [{"id": s.id, "type": s.type, "name": s.name, "url": s.url, "status": s.status,
             "last_error": s.last_error, "chunks": counts.get(s.id, 0)} for s in rows]


@router.post("/sources", status_code=201)
def add_source(body: SourceIn, _=Depends(require_editor), t: Tenant = Depends(tenant_ctx),
               db: Session = Depends(get_db)):
    if not body.url.startswith(("http://", "https://")):
        raise HTTPException(422, "URL must start with http:// or https://")
    s = Source(tenant_id=t.id, type=body.type, url=body.url.strip(), name=body.name)
    db.add(s)
    db.commit()
    return {"id": s.id}


@router.delete("/sources/{source_id}")
def delete_source(source_id: str, _=Depends(require_editor), t: Tenant = Depends(tenant_ctx),
                  db: Session = Depends(get_db)):
    s = db.get(Source, source_id)
    if not s or s.tenant_id != t.id:
        raise HTTPException(404, "Not found")
    db.delete(s)  # chunks cascade
    db.commit()
    return {"deleted": True}


@router.post("/sources/upload", status_code=201)
async def upload_file(request: Request, file: UploadFile = File(...), _=Depends(require_editor),
                      t: Tenant = Depends(tenant_ctx), db: Session = Depends(get_db)):
    enforce(crawl_limiter, f"upload:{t.id}:{client_ip(request)}")
    data = await file.read()
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(413, "File too large (max 10 MB)")
    try:
        return ingest.ingest_uploaded_file(db, t, file.filename or "upload.txt", data)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except gemini.GeminiUnavailable as e:
        raise HTTPException(503, f"Embedding service unavailable: {e}")


class NoteIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    text: str = Field(min_length=20, max_length=50000)


@router.post("/kb/notes", status_code=201)
def add_note(body: NoteIn, _=Depends(require_editor), t: Tenant = Depends(tenant_ctx),
             db: Session = Depends(get_db)):
    """Manual knowledge: paste any text (policies, price lists) when scraping can't reach it."""
    s = Source(tenant_id=t.id, type="file", name=body.title, url=f"note:{body.title}", status="ok")
    db.add(s)
    db.flush()
    try:
        st = embedder.index_document(db, t.id, s.id, s.url, body.title, body.text, kind="file")
    except gemini.GeminiUnavailable as e:
        db.rollback()
        raise HTTPException(503, f"Embedding service unavailable: {e}")
    return {"source_id": s.id, **st}


class InfoIn(BaseModel):
    business_info: dict


@router.put("/kb/info")
def edit_info(body: InfoIn, _=Depends(require_editor), t: Tenant = Depends(tenant_ctx),
              db: Session = Depends(get_db)):
    t.business_info = body.business_info
    db.commit()
    try:
        embedder.upsert_info_chunk(db, t.id, extractor.info_to_text(t.business_info, t.name))
    except gemini.GeminiUnavailable as e:
        raise HTTPException(503, f"Saved, but search index not updated: {e}")
    return {"ok": True}


@router.get("/kb")
def kb_summary(t: Tenant = Depends(tenant_ctx), db: Session = Depends(get_db)):
    chunks = db.scalar(select(func.count()).select_from(Chunk).where(Chunk.tenant_id == t.id)) or 0
    pages = db.scalar(select(func.count(func.distinct(Chunk.source_url))).where(Chunk.tenant_id == t.id,
                                                                               Chunk.kind.in_(("web", "pdf")))) or 0
    return {"chunks": chunks, "pages": pages, "last_crawled_at": t.last_crawled_at, "business_info": t.business_info}


@router.get("/kb/chunks")
def list_chunks(limit: int = 50, t: Tenant = Depends(tenant_ctx), db: Session = Depends(get_db)):
    rows = db.scalars(select(Chunk).where(Chunk.tenant_id == t.id)
                      .order_by(Chunk.id.asc()).limit(min(max(limit, 1), 100))).all()
    return [{"id": c.id, "kind": c.kind, "source_url": c.source_url, "page_title": c.page_title,
             "heading": c.heading, "content": c.content[:1200]} for c in rows]


class ExtractPreviewIn(BaseModel):
    url: str = Field(min_length=8, max_length=2000)


@router.post("/extract-preview")
def extract_preview(body: ExtractPreviewIn, request: Request, t: Tenant = Depends(tenant_ctx)):
    """Stateless single-page extraction sandbox (available to reviewers too; never writes to DB)."""
    url = body.url.strip()
    if not url.startswith(("http://", "https://")):
        raise HTTPException(422, "URL must start with http:// or https://")
    enforce(crawl_limiter, f"preview:{t.id}:{client_ip(request)}")
    s = get_settings()
    crawler = Crawler(start_urls=[url], max_pages=1, max_depth=0, delay=0,
                      user_agent=s.crawl_user_agent, respect_robots=True, fetch_pdfs=False)
    try:
        fetched = list(crawler.crawl())
    except BlockedURL as e:
        raise HTTPException(422, str(e))
    if not fetched:
        msg = crawler.errors[0] if crawler.errors else "Could not fetch that URL (blocked by robots.txt or unreachable)"
        raise HTTPException(422, msg)
    page = fetched[0]
    if page.kind == "json":
        text, info = extractor.json_to_text(page.html)
        title = page.url.rsplit("/", 1)[-1].capitalize() or "JSON Data"
    else:
        pc = extractor.extract_page(page.html, page.url)
        text, title, info = pc.text, pc.title, pc.info
    chunks = chunker.chunk_text(text, title)
    return {"url": page.url, "title": title, "business_info": info, "chunks_count": len(chunks),
            "chunks": [{"heading": c.heading, "content": c.content[:600]} for c in chunks[:15]],
            "text_preview": text[:4000], "errors": crawler.errors, "persisted": False}


def job_out(j: CrawlJob) -> dict:
    return {"id": j.id, "status": j.status, "trigger": j.trigger, "pages_found": j.pages_found,
            "pages_done": j.pages_done, "chunks_added": j.chunks_added, "chunks_reused": j.chunks_reused,
            "chunks_removed": j.chunks_removed, "faqs_generated": j.faqs_generated, "errors": j.errors or [],
            "started_at": j.started_at, "finished_at": j.finished_at, "created_at": j.created_at}


@router.post("/crawl", status_code=202)
def start_crawl(request: Request, background: BackgroundTasks, _=Depends(require_editor),
                t: Tenant = Depends(tenant_ctx), db: Session = Depends(get_db)):
    enforce(crawl_limiter, f"crawl:{t.id}:{client_ip(request)}")
    if not t.consent_scraping:
        raise HTTPException(400, "Confirm that you own or have permission to scrape these sites first.")
    if not db.scalar(select(func.count()).select_from(Source).where(
            Source.tenant_id == t.id, Source.type.in_(("website", "page", "gsheet", "gdoc")))):
        raise HTTPException(400, "Add at least one website URL first.")
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=STALE_JOB_MINUTES)
    active = db.scalars(select(CrawlJob).where(CrawlJob.tenant_id == t.id,
                                               CrawlJob.status.in_(("queued", "running")))).all()
    for j in active:
        if (j.started_at or j.created_at) < cutoff:  # server restarted mid-crawl (free tier sleeps)
            j.status, j.finished_at = "failed", utcnow()
            j.errors = (j.errors or []) + ["Marked failed: no progress for 30 minutes"]
    db.commit()
    if any(j.status in ("queued", "running") for j in active):
        raise HTTPException(409, "A crawl is already running for this tenant")
    job = ingest.create_job(db, t.id, "manual", generate_faqs=True)
    background.add_task(ingest.run_crawl, job.id)
    return job_out(job)


@router.get("/crawl/jobs")
def list_jobs(t: Tenant = Depends(tenant_ctx), db: Session = Depends(get_db)):
    return [job_out(j) for j in db.scalars(select(CrawlJob).where(CrawlJob.tenant_id == t.id)
                                           .order_by(CrawlJob.created_at.desc()).limit(10))]


# ---------------------------------------------------------------- FAQs
class FaqIn(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    answer: str = Field(min_length=2, max_length=1500)
    publish: bool = True


class FaqPatch(BaseModel):
    question: str | None = Field(None, min_length=3, max_length=500)
    answer: str | None = Field(None, min_length=2, max_length=1500)
    status: str | None = Field(None, pattern="^(draft|published)$")


def faq_out(f: FAQ) -> dict:
    return {"id": f.id, "question": f.question, "answer": f.answer, "status": f.status,
            "origin": f.origin, "source_url": f.source_url}


def _faq_for(db: Session, t: Tenant, faq_id: str) -> FAQ:
    f = db.get(FAQ, faq_id)
    if not f or f.tenant_id != t.id:
        raise HTTPException(404, "Not found")
    return f


def _sync(db: Session, f: FAQ) -> None:
    try:
        embedder.sync_faq_chunk(db, f)
    except gemini.GeminiUnavailable as e:
        db.rollback()
        raise HTTPException(503, f"Embedding service unavailable, try again shortly: {e}")


@router.get("/faqs")
def list_faqs(status: str | None = None, t: Tenant = Depends(tenant_ctx), db: Session = Depends(get_db)):
    q = select(FAQ).where(FAQ.tenant_id == t.id).order_by(FAQ.created_at.desc())
    if status:
        q = q.where(FAQ.status == status)
    return [faq_out(f) for f in db.scalars(q)]


@router.post("/faqs", status_code=201)
def create_faq(body: FaqIn, _=Depends(require_editor), t: Tenant = Depends(tenant_ctx),
               db: Session = Depends(get_db)):
    f = FAQ(tenant_id=t.id, question=body.question.strip(), answer=body.answer.strip(), origin="manual",
            status="published" if body.publish else "draft")
    db.add(f)
    db.flush()
    _sync(db, f)
    return faq_out(f)


@router.patch("/faqs/{faq_id}")
def update_faq(faq_id: str, body: FaqPatch, _=Depends(require_editor), t: Tenant = Depends(tenant_ctx),
               db: Session = Depends(get_db)):
    f = _faq_for(db, t, faq_id)
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(f, k, v)
    _sync(db, f)
    return faq_out(f)


@router.post("/faqs/publish-all")
def publish_all(_=Depends(require_editor), t: Tenant = Depends(tenant_ctx), db: Session = Depends(get_db)):
    drafts = db.scalars(select(FAQ).where(FAQ.tenant_id == t.id, FAQ.status == "draft")).all()
    for f in drafts:
        f.status = "published"
        _sync(db, f)
    return {"published": len(drafts)}


@router.delete("/faqs/{faq_id}")
def delete_faq(faq_id: str, _=Depends(require_editor), t: Tenant = Depends(tenant_ctx),
               db: Session = Depends(get_db)):
    f = _faq_for(db, t, faq_id)
    db.execute(delete(Chunk).where(Chunk.tenant_id == t.id, Chunk.source_url == f"faq:{f.id}"))
    db.delete(f)
    db.commit()
    return {"deleted": True}


# ---------------------------------------------------------------- conversations + leads + stats
@router.get("/conversations")
def list_conversations(limit: int = 30, offset: int = 0, t: Tenant = Depends(tenant_ctx),
                       db: Session = Depends(get_db)):
    convs = db.scalars(select(Conversation).where(Conversation.tenant_id == t.id)
                       .order_by(Conversation.last_message_at.desc()).limit(min(limit, 100)).offset(offset)).all()
    out = []
    for c in convs:
        first = db.scalar(select(Message.content).where(Message.conversation_id == c.id, Message.role == "user")
                          .order_by(Message.id).limit(1))
        n = db.scalar(select(func.count(Message.id)).where(Message.conversation_id == c.id))
        out.append({"id": c.id, "channel": c.channel, "session_id": c.session_id, "messages": n,
                    "preview": (first or "")[:120], "has_lead": bool(c.lead_id), "last_message_at": c.last_message_at})
    return out


@router.get("/conversations/{conv_id}")
def get_conversation(conv_id: str, t: Tenant = Depends(tenant_ctx), db: Session = Depends(get_db)):
    c = db.get(Conversation, conv_id)
    if not c or c.tenant_id != t.id:
        raise HTTPException(404, "Not found")
    return {"id": c.id, "channel": c.channel, "lead_state": c.lead_state,
            "messages": [{"role": m.role, "content": m.content, "sources": m.sources, "created_at": m.created_at}
                         for m in c.messages]}


def lead_out(l: Lead) -> dict:
    return {"id": l.id, "name": l.name, "phone": l.phone, "email": l.email, "need": l.need, "source": l.source,
            "status": l.status, "created_at": l.created_at, "transcript": l.transcript}


@router.get("/leads")
def list_leads(t: Tenant = Depends(tenant_ctx), db: Session = Depends(get_db)):
    return [lead_out(l) for l in db.scalars(select(Lead).where(Lead.tenant_id == t.id)
                                            .order_by(Lead.created_at.desc()).limit(500))]


def _csv_safe(v) -> str:
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s  # neutralise spreadsheet formula injection


@router.get("/leads.csv")
def leads_csv(t: Tenant = Depends(tenant_ctx), db: Session = Depends(get_db)):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["created_at", "name", "phone", "email", "need", "source", "status", "transcript"])
    for l in db.scalars(select(Lead).where(Lead.tenant_id == t.id).order_by(Lead.created_at.desc())):
        w.writerow([l.created_at.isoformat(), *(_csv_safe(x) for x in (l.name, l.phone, l.email, l.need, l.source,
                                                                         l.status, l.transcript))])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="leads-{t.slug}.csv"'})


class LeadPatch(BaseModel):
    status: str = Field(pattern="^(new|contacted|won|lost)$")


@router.patch("/leads/{lead_id}")
def update_lead(lead_id: str, body: LeadPatch, _=Depends(require_editor), t: Tenant = Depends(tenant_ctx),
                db: Session = Depends(get_db)):
    l = db.get(Lead, lead_id)
    if not l or l.tenant_id != t.id:
        raise HTTPException(404, "Not found")
    l.status = body.status
    db.commit()
    return lead_out(l)


@router.get("/stats")
def stats(t: Tenant = Depends(tenant_ctx), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    week = now - timedelta(days=7)
    day = now - timedelta(hours=24)
    convs = db.scalar(select(func.count()).select_from(Conversation).where(
        Conversation.tenant_id == t.id, Conversation.created_at >= week)) or 0
    msgs_q = select(func.count(Message.id)).join(Conversation, Conversation.id == Message.conversation_id).where(
        Conversation.tenant_id == t.id, Message.role == "user")
    msgs7 = db.scalar(msgs_q.where(Message.created_at >= week)) or 0
    msgs24 = db.scalar(msgs_q.where(Message.created_at >= day)) or 0
    leads_total = db.scalar(select(func.count()).select_from(Lead).where(Lead.tenant_id == t.id)) or 0
    leads7 = db.scalar(select(func.count()).select_from(Lead).where(Lead.tenant_id == t.id, Lead.created_at >= week)) or 0
    by_source = dict(db.execute(select(Lead.source, func.count()).where(Lead.tenant_id == t.id)
                                .group_by(Lead.source)).all())
    return {"conversations_7d": convs, "messages_7d": msgs7, "leads_7d": leads7, "leads_total": leads_total,
            "leads_by_source": by_source, "messages_24h": msgs24,
            "daily_cap": get_settings().daily_message_cap_per_tenant}
