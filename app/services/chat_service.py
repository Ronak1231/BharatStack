"""Orchestrates one customer message: memory, retrieval, answer, lead capture. Used by web and WhatsApp."""
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Conversation, Message, Tenant, utcnow
from app.services import emailer, gemini, leads, rag
from app.services.textutil import clean_user_text, has_devanagari

log = logging.getLogger(__name__)
CAP_MSG = {
    "en": "We're receiving a lot of messages today. Please share your name and phone number and our team will call you back.",
    "hi": "आज बहुत सारे संदेश आ रहे हैं। कृपया अपना नाम और फ़ोन नंबर साझा करें, हमारी टीम आपको कॉल करेगी।",
}


def get_or_create_conversation(db: Session, tenant: Tenant, session_id: str, channel: str) -> Conversation:
    conv = db.scalar(select(Conversation).where(Conversation.tenant_id == tenant.id,
                                                Conversation.session_id == session_id))
    if not conv:
        conv = Conversation(tenant_id=tenant.id, session_id=session_id, channel=channel)
        db.add(conv)
        db.flush()
    return conv


def _daily_user_messages(db: Session, tenant_id: str) -> int:
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    return db.scalar(select(func.count(Message.id)).join(Conversation, Conversation.id == Message.conversation_id)
                     .where(Conversation.tenant_id == tenant_id, Message.role == "user",
                            Message.created_at >= since)) or 0


def handle_message(db: Session, tenant: Tenant, session_id: str, text: str, channel: str = "web",
                   external_id: str | None = None) -> dict:
    s = get_settings()
    text = clean_user_text(text)
    conv = get_or_create_conversation(db, tenant, session_id, channel)
    history = [(m.role, m.content) for m in conv.messages[-10:]]
    capped = _daily_user_messages(db, tenant.id) >= s.daily_message_cap_per_tenant
    user_msg = Message(conversation_id=conv.id, role="user", content=text, external_id=external_id)
    db.add(user_msg)
    db.flush()
    conv.messages.append(user_msg)

    result = None
    if capped:
        result = rag.RagResult(CAP_MSG["hi" if has_devanagari(text) else "en"], False, "handoff")
    else:
        try:
            # Short follow-ups ("how much?") lose context, so retrieve with the last two customer turns.
            prev_user = next((t for r, t in reversed(history) if r == "user"), "")
            chunks = rag.retrieve(db, tenant.id, f"{prev_user}\n{text}".strip())
            result = rag.answer(tenant, history, conv.lead_state or {}, text, chunks)
        except gemini.GeminiUnavailable as e:
            log.error("Gemini unavailable for tenant %s: %s", tenant.slug, e)
            result = rag.RagResult(rag.fallback_reply(text), False, "handoff")

    state = leads.update_lead_state(conv.lead_state or {}, result.lead, text, result.intent)
    conv.lead_state = state
    bot_msg = Message(conversation_id=conv.id, role="assistant", content=result.reply, sources=result.sources)
    db.add(bot_msg)
    db.flush()
    conv.messages.append(bot_msg)
    conv.last_message_at = utcnow()
    lead, created = leads.save_or_update_lead(db, tenant, conv, state)
    db.commit()
    if created and lead:
        emailer.notify_lead_async(tenant.owner_email, tenant.name, {
            "name": lead.name, "phone": lead.phone, "email": lead.email, "need": lead.need,
            "source": lead.source, "transcript": lead.transcript})
    return {"reply": result.reply, "sources": result.sources, "session_id": session_id,
            "lead_captured": bool(lead), "answer_found": result.answer_found}
