import re
import uuid
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import Tenant
from app.services import chat_service
from app.services.ratelimit import RateLimiter, client_ip, enforce

router = APIRouter(prefix="/api", tags=["chat"])
per_tenant_limiter = RateLimiter(get_settings().chat_rate_limit_per_min, 60)
per_ip_limiter = RateLimiter(60, 60)
SESSION_RE = re.compile(r"^[A-Za-z0-9_\-]{8,64}$")


class ChatIn(BaseModel):
    message: str
    session_id: str | None = None


def tenant_from_key(db: Session, key: str | None, request: Request) -> Tenant:
    tenant = db.scalar(select(Tenant).where(Tenant.api_key == (key or ""))) if key else None
    if not tenant or not tenant.is_active:
        raise HTTPException(401, "Invalid API key")
    origin = request.headers.get("origin")
    if tenant.allowed_domains and origin:
        host = (urlparse(origin).hostname or "").lower()
        if not any(host == d or host.endswith("." + d) for d in (x.lower().strip() for x in tenant.allowed_domains)):
            raise HTTPException(403, "This website is not allowed to use the chatbot")
    return tenant


@router.get("/demo-config")
def demo_config(db: Session = Depends(get_db)):
    """Public config for the built-in sample demo site (/demo.html); only exposes dedicated demo slugs."""
    t = (db.scalar(select(Tenant).where(Tenant.slug == "tandoor-demo", Tenant.is_active.is_(True)))
         or db.scalar(select(Tenant).where(Tenant.slug == "demo", Tenant.is_active.is_(True))))
    if not t:
        raise HTTPException(404, "No public demo tenant configured")
    return {"ok": True, "key": t.api_key, "bot_name": t.bot_name, "greeting": t.greeting,
            "brand_color": t.brand_color, "business_name": t.name}


@router.get("/widget-config")
def widget_config(key: str, request: Request, db: Session = Depends(get_db)):
    """Also doubles as the 'wake up' ping the widget sends when the free-tier server is cold."""
    t = tenant_from_key(db, key, request)
    return {"ok": True, "bot_name": t.bot_name, "greeting": t.greeting, "brand_color": t.brand_color,
            "business_name": t.name}


@router.post("/chat")
def chat(body: ChatIn, request: Request, x_api_key: str | None = Header(None), db: Session = Depends(get_db)):
    enforce(per_ip_limiter, client_ip(request))
    tenant = tenant_from_key(db, x_api_key, request)
    enforce(per_tenant_limiter, f"{tenant.id}:{client_ip(request)}")
    message = (body.message or "").strip()
    if not message:
        raise HTTPException(422, "Message is empty")
    if len(message) > 1000:
        raise HTTPException(422, "Message is too long (max 1000 characters)")
    session_id = body.session_id if body.session_id and SESSION_RE.match(body.session_id) else uuid.uuid4().hex
    return chat_service.handle_message(db, tenant, session_id, message, channel="web")
