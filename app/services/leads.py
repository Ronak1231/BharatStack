"""Lead state machine: merge details from the model and from regexes, validate, persist."""
import re

from sqlalchemy.orm import Session

from app.models import Conversation, Lead, Message, Tenant
from app.services.textutil import find_emails, find_phones

NAME_RE = re.compile(r"(?:my name is|i am|i'm|this is|mera naam|maza naav|majhe naav)\s+([A-Za-z\u0900-\u097F][\w\u0900-\u097F .'-]{1,40})",
                     re.I)
STOP_WORDS = {"interested", "looking", "here", "calling", "fine", "good", "okay", "ok", "not", "just"}
FIELDS = ("name", "phone", "email", "need")


def _clean_name(raw) -> str | None:
    if not isinstance(raw, str):
        return None
    name = re.split(r"\b(?:and|phone|number|mobile|my|hai|है)\b|[,.\d]", raw.strip(), 1, flags=re.I)[0].strip()
    if 1 < len(name) <= 60 and name.split()[0].lower() not in STOP_WORDS:
        return name
    return None


def update_lead_state(state: dict, model_lead: dict | None, user_text: str, intent: str = "info") -> dict:
    """Merge model-extracted details with deterministic regex extraction from the customer's own text."""
    new = {k: (state or {}).get(k) for k in FIELDS}
    model_lead = model_lead or {}
    # Deterministic extraction first: it can't be hallucinated.
    phones = find_phones(user_text)
    if phones:
        new["phone"] = phones[0]
    mails = find_emails(user_text)
    if mails:
        new["email"] = mails[0]
    m = NAME_RE.search(user_text or "")
    if m and (nm := _clean_name(m.group(1))):
        new["name"] = nm
    # Model-provided details only fill gaps, and must be validated.
    # Phone numbers are accepted ONLY from the customer's own text (regex above), never from the model.
    if not new.get("email") and isinstance(model_lead.get("email"), str) and find_emails(model_lead["email"]):
        new["email"] = find_emails(model_lead["email"])[0]
    if not new.get("name") and (nm := _clean_name(model_lead.get("name"))):
        new["name"] = nm
    need = model_lead.get("need")
    if isinstance(need, str) and need.strip():
        new["need"] = need.strip()[:300]
    elif not new.get("need") and intent in ("buying", "handoff"):
        new["need"] = (user_text or "").strip()[:200]
    return new


def is_complete(state: dict) -> bool:
    return bool(state.get("name") and (state.get("phone") or state.get("email")))


def transcript_of(messages: list[Message]) -> str:
    return "\n".join(f"{'Customer' if m.role == 'user' else 'Bot'}: {m.content}" for m in messages)


def save_or_update_lead(db: Session, tenant: Tenant, conv: Conversation, state: dict) -> tuple[Lead | None, bool]:
    """Returns (lead, created). A lead is created once name + contact are known; later details update it."""
    if not is_complete(state):
        return None, False
    transcript = transcript_of(conv.messages)
    lead = db.get(Lead, conv.lead_id) if conv.lead_id else None
    if lead:
        for f in FIELDS:
            if state.get(f):
                setattr(lead, f, state[f])
        lead.transcript = transcript
        return lead, False
    lead = Lead(tenant_id=tenant.id, conversation_id=conv.id, name=state.get("name") or "",
                phone=state.get("phone") or "", email=state.get("email") or "", need=state.get("need") or "",
                source=conv.channel, transcript=transcript)
    db.add(lead)
    db.flush()
    conv.lead_id = lead.id
    return lead, True
