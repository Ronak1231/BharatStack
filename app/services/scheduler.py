"""Weekly re-scrape. Render free has no cron jobs, so run this from GitHub Actions or cron-job.org."""
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select

from app.db import SessionLocal
from app.models import CrawlJob, Source, Tenant
from app.services import ingest

log = logging.getLogger(__name__)


def rescrape_due(max_tenants: int = 5, older_than_days: int = 7) -> list[str]:
    """Re-crawl tenants that opted in, gave consent, and were last crawled > N days ago (oldest first)."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=older_than_days)
    done: list[str] = []
    with SessionLocal() as db:
        busy = {j.tenant_id for j in db.scalars(select(CrawlJob).where(CrawlJob.status.in_(("queued", "running"))))}
        has_site = select(Source.tenant_id).where(Source.type.in_(("website", "page", "gsheet", "gdoc")))
        tenants = db.scalars(
            select(Tenant).where(Tenant.is_active, Tenant.auto_rescrape, Tenant.consent_scraping,
                                 Tenant.id.in_(has_site),
                                 or_(Tenant.last_crawled_at.is_(None), Tenant.last_crawled_at < cutoff))
            .order_by(Tenant.last_crawled_at.asc().nullsfirst()).limit(max_tenants)).all()
        job_ids = [(t.slug, ingest.create_job(db, t.id, "schedule", generate_faqs=False).id)
                   for t in tenants if t.id not in busy]
    for slug, job_id in job_ids:  # sequential: stay inside Gemini's per-minute quota
        log.info("Re-scraping %s", slug)
        ingest.run_crawl(job_id)
        done.append(slug)
    return done
