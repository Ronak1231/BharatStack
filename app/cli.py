"""CLI:  python -m app.cli <command>

  bootstrap                                  create the super admin from SUPERADMIN_EMAIL / SUPERADMIN_PASSWORD
  seed                                       create the demo gym tenant (+ sample knowledge if GEMINI_API_KEY is set)
  scrape --tenant demo --url https://...     crawl a site into a tenant's knowledge base
  rescrape-due                               re-crawl tenants not refreshed in 7 days (run weekly)
"""
import argparse
import sys

from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal
from app.models import Source, Tenant, User, utcnow
from app.security import hash_password


def cmd_bootstrap(_args) -> int:
    s = get_settings()
    with SessionLocal() as db:
        email = s.superadmin_email.strip().lower()
        if db.scalar(select(User).where(User.email == email)):
            print(f"Super admin {email} already exists.")
            return 0
        db.add(User(email=email, password_hash=hash_password(s.superadmin_password), role="super_admin"))
        db.commit()
        print(f"Created super admin {email}")
    return 0


def cmd_seed(_args) -> int:
    from app.seed import seed_demo
    info = seed_demo(with_knowledge=bool(get_settings().gemini_api_key))
    print("Demo tenant:", info)
    return 0


def cmd_seed_tandoor(_args) -> int:
    from app.seed import ensure_reviewer_user, seed_tandoor_demo
    s = get_settings()
    info = seed_tandoor_demo(with_knowledge=bool(s.gemini_api_key))
    print("Tandoor demo tenant:", info)
    if s.reviewer_email and s.reviewer_password:
        r = ensure_reviewer_user(s.reviewer_email, s.reviewer_password, "tandoor-demo")
        print("Reviewer user:", r)
    return 0


def cmd_scrape(args) -> int:
    from app.services import ingest
    with SessionLocal() as db:
        tenant = db.scalar(select(Tenant).where(Tenant.slug == args.tenant))
        if not tenant:
            print(f"No tenant with slug '{args.tenant}'. Run `python -m app.cli seed` first.")
            return 1
        if not tenant.consent_scraping:
            if not args.confirm_permission:
                print("This tenant has not confirmed scraping consent. Only scrape sites the client owns or has "
                      "permission to scrape, then re-run with --confirm-permission.")
                return 1
            tenant.consent_scraping, tenant.consent_at = True, utcnow()
            tenant.consent_note = "Confirmed via CLI"
        if args.max_pages:
            tenant.max_pages = args.max_pages
        if not db.scalar(select(Source).where(Source.tenant_id == tenant.id, Source.url == args.url)):
            db.add(Source(tenant_id=tenant.id, type="website", url=args.url))
        db.commit()
        job = ingest.create_job(db, tenant.id, "cli", generate_faqs=not args.no_faqs)
        job_id = job.id
    ingest.run_crawl(job_id)
    with SessionLocal() as db:
        from app.models import CrawlJob
        j = db.get(CrawlJob, job_id)
        print(f"status={j.status} pages={j.pages_done}/{j.pages_found} chunks +{j.chunks_added} "
              f"={j.chunks_reused} -{j.chunks_removed} faqs={j.faqs_generated}")
        for e in (j.errors or [])[:15]:
            print("  !", e)
        return 0 if j.status == "done" else 2


def cmd_rescrape(_args) -> int:
    from app.services import scheduler
    done = scheduler.rescrape_due()
    print("Re-scraped:", ", ".join(done) or "nothing due")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.cli", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("bootstrap").set_defaults(fn=cmd_bootstrap)
    sub.add_parser("seed").set_defaults(fn=cmd_seed)
    sub.add_parser("seed-tandoor").set_defaults(fn=cmd_seed_tandoor)
    sc = sub.add_parser("scrape")
    sc.add_argument("--tenant", required=True)
    sc.add_argument("--url", required=True)
    sc.add_argument("--max-pages", type=int)
    sc.add_argument("--no-faqs", action="store_true")
    sc.add_argument("--confirm-permission", action="store_true",
                    help="I own this site or have the owner's permission to scrape it")
    sc.set_defaults(fn=cmd_scrape)
    sub.add_parser("rescrape-due").set_defaults(fn=cmd_rescrape)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
