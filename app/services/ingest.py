"""Knowledge-base build pipeline: crawl -> clean -> extract -> chunk -> embed -> FAQ drafts."""
import json
import logging
import re
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import prompts
from app.config import get_settings
from app.db import SessionLocal
from app.models import FAQ, CrawlJob, Source, Tenant
from app.services import embedder, extractor, gemini, sources
from app.services.crawler import Crawler

log = logging.getLogger(__name__)
KEYWORD_RE = re.compile(r"faq|about|price|pricing|fee|plan|member|service|contact|class|course|program", re.I)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _add_error(job: CrawlJob, msg: str) -> None:
    job.errors = (job.errors or []) + [msg[:300]]


def _generate_faqs(db: Session, tenant: Tenant, pages: list[extractor.PageContent]) -> int:
    ranked = sorted(pages, key=lambda p: (0 if KEYWORD_RE.search(p.url + p.title) else 1, len(p.url)))
    parts, budget = [], 60000
    for p in ranked:
        piece = f"URL: {p.url}\n{prompts.sanitize_untrusted(p.text, 3500)}"
        if budget - len(piece) < 0:
            break
        budget -= len(piece)
        parts.append(piece)
    if not parts:
        return 0
    prompt = prompts.FAQ_PROMPT.format(n=20, business_type=tenant.business_type, content="\n\n---\n\n".join(parts))
    data = gemini.parse_json_loose(gemini.generate_text(prompt, json_mode=True, temperature=0.2, max_tokens=3000))
    if not isinstance(data, list):
        return 0
    existing = {f.question.strip().lower() for f in db.scalars(select(FAQ).where(FAQ.tenant_id == tenant.id))}
    n = 0
    for item in data:
        if not isinstance(item, dict) or not item.get("question") or not item.get("answer"):
            continue
        q = str(item["question"]).strip()
        if q.lower() in existing:
            continue
        existing.add(q.lower())
        db.add(FAQ(tenant_id=tenant.id, question=q[:500], answer=str(item["answer"]).strip()[:1500],
                   source_url=str(item.get("source_url") or "")[:500], origin="generated", status="draft"))
        n += 1
    db.commit()
    return n


def run_crawl(job_id: str, session_factory=SessionLocal, crawler_factory=Crawler) -> None:
    """Runs in a background thread. Own DB session; never raises (errors are stored on the job)."""
    db = session_factory()
    job = db.get(CrawlJob, job_id)
    if not job:
        db.close()
        return
    try:
        tenant = db.get(Tenant, job.tenant_id)
        job.status, job.started_at, job.errors = "running", _now(), []
        db.commit()
        if not tenant.consent_scraping:
            raise PermissionError("Scraping consent has not been confirmed for this tenant.")
        s = get_settings()
        srcs = db.scalars(select(Source).where(Source.tenant_id == tenant.id,
                                               Source.type.in_(("website", "page", "gsheet", "gdoc")))).all()
        if not srcs:
            raise ValueError("Add at least one website URL first.")
        all_pages: list[extractor.PageContent] = []
        seen_hashes: set[str] = set()
        info: dict = {}
        embed_failures = 0
        for src in srcs:
            src.status, src.last_error = "running", ""
            db.commit()
            try:
                if src.type in ("gsheet", "gdoc"):
                    text = sources.fetch_google_doc(src.url)
                    st = embedder.index_document(db, tenant.id, src.id, src.url, src.name or "Google document",
                                                 text, kind="file")
                    _tally(job, st)
                    job.pages_found += 1
                    job.pages_done += 1
                    src.status = "ok"
                    db.commit()
                    continue
                web = src.type == "website"
                crawler = crawler_factory(
                    start_urls=[src.url], max_pages=tenant.max_pages if web else 1,
                    max_depth=tenant.max_depth if web else 0, delay=s.crawl_delay_seconds,
                    user_agent=s.crawl_user_agent, use_playwright=tenant.use_playwright,
                    fetch_pdfs=tenant.crawl_pdfs, max_pdf_bytes=s.crawl_max_pdf_mb * 1024 * 1024)
                kept_urls: set[str] = set()
                for page in crawler.crawl():
                    job.pages_found = max(job.pages_found, crawler.pages_found)
                    try:
                        if page.kind == "pdf":
                            text, title = sources.pdf_to_text(page.data), page.url.rsplit("/", 1)[-1]
                            kind = "pdf"
                        elif page.kind == "json":
                            text, json_info = extractor.json_to_text(page.html)
                            title = page.url.rsplit("/", 1)[-1].capitalize() or "API Data"
                            kind = "web"
                            info = extractor.merge_info(info, json_info)
                            all_pages.append(extractor.PageContent(url=page.url, title=title, text=text, headings=[title], info=json_info))
                        else:
                            pc = extractor.extract_page(page.html, page.url)
                            text, title, kind = pc.text, pc.title, "web"
                            info = extractor.merge_info(info, pc.info)
                            all_pages.append(pc)
                        h = _hash(text)
                        if len(text) < 80 or h in seen_hashes:
                            continue  # empty or duplicate content under a different URL
                        seen_hashes.add(h)
                        st = embedder.index_document(db, tenant.id, src.id, page.url, title, text, kind=kind)
                        _tally(job, st)
                        kept_urls.add(page.url)
                        embed_failures = 0
                    except gemini.GeminiUnavailable as e:
                        embed_failures += 1
                        _add_error(job, f"{page.url}: embedding failed ({e})")
                        if embed_failures >= 3:
                            raise
                    except Exception as e:  # one bad page must not kill the crawl
                        _add_error(job, f"{page.url}: {type(e).__name__}: {e}")
                    finally:  # skipped/duplicate pages still count as processed (progress bar)
                        job.pages_done += 1
                        db.commit()
                for e in crawler.errors:
                    _add_error(job, e)
                if kept_urls:  # only prune when the crawl actually produced pages
                    job.chunks_removed += embedder.delete_stale_urls(db, tenant.id, src.id, ("web", "pdf"), kept_urls)
                src.status = "ok" if kept_urls else "error"
                src.last_error = "" if kept_urls else "No pages could be read"
            except gemini.GeminiUnavailable:
                raise
            except Exception as e:
                src.status, src.last_error = "error", f"{type(e).__name__}: {e}"[:300]
                _add_error(job, f"{src.url}: {src.last_error}")
            db.commit()

        if job.pages_done == 0 or (not all_pages and not job.chunks_added and not job.chunks_reused):
            raise ValueError("No pages could be read. Check the URL, robots.txt rules, and the errors listed.")
        if all_pages:
            try:
                llm_info = extractor.extract_business_info_llm(all_pages, info)
                info = extractor.merge_info(info, llm_info)  # regex/JSON-LD values win for contact fields
            except gemini.GeminiUnavailable as e:
                _add_error(job, f"Business-info extraction skipped: {e}")
            tenant.business_info = info
            embedder.upsert_info_chunk(db, tenant.id, extractor.info_to_text(info, tenant.name))
            if job.generate_faqs:
                try:
                    job.faqs_generated = _generate_faqs(db, tenant, all_pages)
                except gemini.GeminiUnavailable as e:
                    _add_error(job, f"FAQ generation skipped: {e}")
        tenant.last_crawled_at = _now()
        job.status = "done"
    except Exception as e:
        log.exception("Crawl job %s failed", job_id)
        db.rollback()
        job = db.get(CrawlJob, job_id)
        job.status = "failed"
        _add_error(job, f"{type(e).__name__}: {e}")
    finally:
        job.finished_at = _now()
        db.commit()
        db.close()


def _hash(text: str) -> str:
    from app.services.textutil import sha256
    return sha256(re.sub(r"\s+", " ", text).strip().lower())


def _tally(job: CrawlJob, st: dict) -> None:
    job.chunks_added += st["added"]
    job.chunks_reused += st["reused"]
    job.chunks_removed += st["removed"]


def ingest_uploaded_file(db: Session, tenant: Tenant, filename: str, data: bytes) -> dict:
    text = sources.file_to_text(filename, data)
    if len(text.strip()) < 40:
        raise ValueError("No readable text found in the file (scanned PDFs need OCR first).")
    src = Source(tenant_id=tenant.id, type="file", name=filename, url=f"file:{filename}", status="ok")
    db.add(src)
    db.flush()
    st = embedder.index_document(db, tenant.id, src.id, f"file:{filename}", filename, text, kind="file")
    return {"source_id": src.id, **st}


def create_job(db: Session, tenant_id: str, trigger: str, generate_faqs: bool = True) -> CrawlJob:
    job = CrawlJob(tenant_id=tenant_id, trigger=trigger, generate_faqs=generate_faqs)
    db.add(job)
    db.commit()
    return job
