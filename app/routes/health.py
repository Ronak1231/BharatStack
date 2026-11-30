import hmac

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException
from sqlalchemy import text

from app.config import get_settings
from app.db import engine
from app.services import scheduler

router = APIRouter(tags=["health"])


@router.api_route("/health", methods=["GET", "HEAD"])
def health():
    """No DB access on purpose: uptime pingers keep Render awake without waking Neon (saves compute hours)."""
    return {"status": "ok"}


@router.get("/health/db")
def health_db():
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok", "db": "up"}


@router.post("/internal/cron/rescrape")
def cron_rescrape(background: BackgroundTasks, x_cron_secret: str = Header("")):
    secret = get_settings().cron_secret
    if not secret or not hmac.compare_digest(x_cron_secret, secret):
        raise HTTPException(403, "Forbidden")
    background.add_task(scheduler.rescrape_due)
    return {"status": "started"}
