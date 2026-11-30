"""Retrieval + grounded answer generation. Pure functions where possible so they are easy to test."""
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import prompts
from app.config import get_settings
from app.models import Chunk
from app.services import gemini
from app.services.textutil import has_devanagari

log = logging.getLogger(__name__)
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


@dataclass
class Retrieved:
    content: str
    source_url: str
    page_title: str
    heading: str
    kind: str
    distance: float


@dataclass
class RagResult:
    reply: str
    answer_found: bool = True
    intent: str = "info"
    lead: dict = field(default_factory=dict)
    sources: list[dict] = field(default_factory=list)


def retrieve(db: Session, tenant_id: str, query: str, k: int | None = None) -> list[Retrieved]:
    s = get_settings()
    vec = gemini.embed_query(query)
    dist = Chunk.embedding.cosine_distance(vec).label("dist")
    rows = db.execute(select(Chunk.content, Chunk.source_url, Chunk.page_title, Chunk.heading, Chunk.kind, dist)
                      .where(Chunk.tenant_id == tenant_id).order_by(dist).limit(k or s.rag_top_k)).all()
    return [Retrieved(*r) for r in rows if r.dist <= s.rag_max_distance]


def is_open_now(working_hours: dict, tz: str, now: datetime | None = None) -> bool | None:
    """working_hours like {"mon": "06:00-22:00", "sun": "closed"}. None when not configured."""
    if not working_hours:
        return None
    try:
        local = (now or datetime.now(ZoneInfo(tz))).astimezone(ZoneInfo(tz))
    except Exception:
        return None
    spec = str(working_hours.get(DAYS[local.weekday()], "")).strip().lower()
    if not spec or spec == "closed":
        return False
    try:
        for part in spec.split(","):
            a, b = part.strip().split("-")
            if a.strip() <= local.strftime("%H:%M") < b.strip():
                return True
    except ValueError:
        return None
    return False


def format_context(chunks: list[Retrieved]) -> str:
    if not chunks:
        return "(no relevant information found)"
    parts = []
    for i, c in enumerate(chunks, 1):
        src = c.source_url if c.source_url.startswith("http") else (c.heading if c.heading.startswith("http") else "")
        parts.append(f"[{i}] source: {src or c.page_title}\n{prompts.sanitize_untrusted(c.content)}")
    return "\n\n".join(parts)


def parse_model_output(raw: str) -> dict | None:
    data = gemini.parse_json_loose(raw)
    if not isinstance(data, dict) or not isinstance(data.get("reply"), str) or not data["reply"].strip():
        return None
    lead = data.get("lead") if isinstance(data.get("lead"), dict) else {}
    intent = data.get("intent") if data.get("intent") in ("info", "buying", "handoff", "smalltalk", "other") else "info"
    return {"reply": data["reply"].strip(), "answer_found": bool(data.get("answer_found", True)),
            "intent": intent, "lead": lead}


def pick_sources(chunks: list[Retrieved], limit: int = 2) -> list[dict]:
    out, seen = [], set()
    for c in chunks:
        url = c.source_url if c.source_url.startswith("http") else (c.heading if c.heading.startswith("http") else "")
        if url and url not in seen:
            seen.add(url)
            out.append({"title": c.page_title or url, "url": url})
        if len(out) >= limit:
            break
    return out


FALLBACK = {
    "en": "Sorry, I'm having trouble right now. Please share your name and phone number and our team will get back to you shortly.",
    "hi": "क्षमा करें, अभी कुछ समस्या आ रही है। कृपया अपना नाम और फ़ोन नंबर साझा करें, हमारी टीम जल्द ही आपसे संपर्क करेगी।",
}


def fallback_reply(user_message: str) -> str:
    return FALLBACK["hi" if has_devanagari(user_message) else "en"]


def answer(tenant, history: list[tuple[str, str]], lead_state: dict, user_message: str,
           chunks: list[Retrieved], now: datetime | None = None) -> RagResult:
    """Ask Gemini for a grounded JSON answer. Raises gemini.GeminiUnavailable on outage/quota."""
    system = prompts.build_system_prompt(tenant, is_open_now(tenant.working_hours, tenant.timezone, now))
    hist = "\n".join(f"{'customer' if r == 'user' else 'assistant'}: {prompts.sanitize_untrusted(t, 600)}"
                     for r, t in history[-10:]) or "(start of conversation)"
    status = {True: "open now", False: "closed now", None: "unknown"}[is_open_now(tenant.working_hours, tenant.timezone, now)]
    user_prompt = prompts.USER_TEMPLATE.format(
        history=hist, lead=json.dumps({k: v for k, v in (lead_state or {}).items() if v}, ensure_ascii=False),
        status=status, context=format_context(chunks), message=prompts.DELIMITER_RE.sub("", user_message))
    parsed = None
    for attempt in range(2):  # one re-ask if the model returns malformed JSON
        raw = gemini.generate_text(user_prompt, system=system, json_mode=True, temperature=0.2, max_tokens=700)
        parsed = parse_model_output(raw)
        if parsed:
            break
        log.warning("Malformed model output (attempt %d): %.200s", attempt + 1, raw)
    if not parsed:
        return RagResult(reply=fallback_reply(user_message), answer_found=False, intent="handoff")
    sources = pick_sources(chunks) if parsed["answer_found"] else []
    return RagResult(parsed["reply"], parsed["answer_found"], parsed["intent"], parsed["lead"], sources)
