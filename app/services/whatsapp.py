import hashlib
import hmac
import logging
from dataclasses import dataclass

import httpx

from app.config import get_settings

log = logging.getLogger(__name__)


@dataclass
class Inbound:
    phone_number_id: str
    sender: str
    msg_id: str
    msg_type: str
    text: str


def verify_signature(body: bytes, header: str | None) -> bool:
    """Meta signs webhooks with HMAC-SHA256 using the app secret. If no secret is set we can't verify."""
    secret = get_settings().whatsapp_app_secret
    if not secret:
        return True
    if not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.split("=", 1)[1])


def parse_inbound(payload: dict) -> list[Inbound]:
    out = []
    for entry in payload.get("entry", []) or []:
        for change in entry.get("changes", []) or []:
            value = change.get("value", {}) or {}
            pnid = (value.get("metadata") or {}).get("phone_number_id", "")
            for m in value.get("messages", []) or []:
                mtype = m.get("type", "")
                text = (m.get("text") or {}).get("body", "") if mtype == "text" else ""
                if mtype == "button":
                    text = (m.get("button") or {}).get("text", "")
                if mtype == "interactive":
                    i = m.get("interactive") or {}
                    text = ((i.get("button_reply") or i.get("list_reply") or {}).get("title", ""))
                out.append(Inbound(pnid, m.get("from", ""), m.get("id", ""), mtype, text))
    return out


def send_text(phone_number_id: str, to: str, text: str, token: str) -> bool:
    s = get_settings()
    url = f"https://graph.facebook.com/{s.whatsapp_graph_version}/{phone_number_id}/messages"
    try:
        r = httpx.post(url, headers={"Authorization": f"Bearer {token}"}, timeout=20,
                       json={"messaging_product": "whatsapp", "to": to, "type": "text",
                             "text": {"body": text[:4000], "preview_url": True}})
        if r.status_code >= 300:
            log.error("WhatsApp send failed %s: %s", r.status_code, r.text[:300])
        return r.status_code < 300
    except httpx.HTTPError as e:
        log.error("WhatsApp send error: %s", e)
        return False
