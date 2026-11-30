import json
import logging

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, Response
from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal
from app.models import Message, Tenant
from app.security import decrypt_secret
from app.services import chat_service, whatsapp

router = APIRouter(tags=["whatsapp"])
log = logging.getLogger(__name__)
NON_TEXT = "Sorry, I can only read text messages right now. Please type your question."


@router.get("/webhooks/whatsapp")
def verify(hub_mode: str = Query("", alias="hub.mode"), hub_token: str = Query("", alias="hub.verify_token"),
           hub_challenge: str = Query("", alias="hub.challenge")):
    s = get_settings()
    if hub_mode == "subscribe" and s.whatsapp_verify_token and hub_token == s.whatsapp_verify_token:
        return Response(content=hub_challenge, media_type="text/plain")
    raise HTTPException(403, "Verification failed")


@router.post("/webhooks/whatsapp")
async def receive(request: Request, background: BackgroundTasks):
    body = await request.body()
    if not whatsapp.verify_signature(body, request.headers.get("x-hub-signature-256")):
        raise HTTPException(403, "Bad signature")
    try:
        payload = json.loads(body or b"{}")
    except json.JSONDecodeError:
        raise HTTPException(400, "Invalid JSON")
    msgs = whatsapp.parse_inbound(payload)
    if msgs:
        background.add_task(process_inbound, msgs)  # reply later; Meta needs a fast 200
    return {"status": "ok"}


def process_inbound(msgs: list[whatsapp.Inbound]) -> None:
    for m in msgs:
        try:
            with SessionLocal() as db:
                tenant = db.scalar(select(Tenant).where(Tenant.whatsapp_phone_number_id == m.phone_number_id))
                if not tenant or not tenant.is_active:
                    log.warning("No tenant for phone_number_id=%s", m.phone_number_id)
                    continue
                if m.msg_id and db.scalar(select(Message.id).where(Message.external_id == m.msg_id)):
                    continue  # Meta retries webhooks (esp. during cold starts); never answer twice
                token = decrypt_secret(tenant.whatsapp_token_enc) or get_settings().whatsapp_token
                if m.msg_type not in ("text", "button", "interactive") or not m.text.strip():
                    whatsapp.send_text(m.phone_number_id, m.sender, NON_TEXT, token)
                    continue
                result = chat_service.handle_message(db, tenant, f"wa:{m.sender}", m.text, channel="whatsapp",
                                                     external_id=m.msg_id)
                whatsapp.send_text(m.phone_number_id, m.sender, result["reply"], token)
        except Exception:
            log.exception("Failed to process WhatsApp message %s", m.msg_id)
