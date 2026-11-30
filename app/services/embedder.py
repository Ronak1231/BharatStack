"""Chunk -> hash -> embed (only what changed) -> store in pgvector."""
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import FAQ, Chunk
from app.services import gemini
from app.services.chunker import chunk_text
from app.services.textutil import sha256


def index_document(db: Session, tenant_id: str, source_id: str | None, url: str, title: str,
                   text: str, kind: str = "web", heading_override: str | None = None) -> dict:
    """Idempotent: re-embeds only chunks whose content hash is new; removes chunks that disappeared."""
    chunks, seen = [], set()
    for c in chunk_text(text, title):
        h = sha256(c.content)
        if h not in seen:
            seen.add(h)
            chunks.append((c, h))
    existing = {c.content_hash: c for c in db.scalars(
        select(Chunk).where(Chunk.tenant_id == tenant_id, Chunk.source_url == url, Chunk.kind == kind))}
    fresh = [(c, h) for c, h in chunks if h not in existing]
    vectors = gemini.embed_documents([c.content for c, _ in fresh])
    vec_by_hash = {h: v for (_, h), v in zip(fresh, vectors)}
    added = reused = 0
    for pos, (c, h) in enumerate(chunks):
        if h in existing:
            existing[h].position = pos
            reused += 1
        else:
            db.add(Chunk(tenant_id=tenant_id, source_id=source_id, kind=kind, source_url=url,
                         page_title=title, heading=heading_override or c.heading, content=c.content,
                         content_hash=h, embedding=vec_by_hash[h], position=pos))
            added += 1
    stale = [c.id for h, c in existing.items() if h not in seen]
    if stale:
        db.execute(delete(Chunk).where(Chunk.id.in_(stale)))
    db.commit()
    return {"added": added, "reused": reused, "removed": len(stale)}


def delete_stale_urls(db: Session, tenant_id: str, source_id: str, kinds: tuple, keep_urls: set[str]) -> int:
    rows = db.scalars(select(Chunk).where(Chunk.tenant_id == tenant_id, Chunk.source_id == source_id,
                                          Chunk.kind.in_(kinds))).all()
    stale = [c.id for c in rows if c.source_url not in keep_urls]
    if stale:
        db.execute(delete(Chunk).where(Chunk.id.in_(stale)))
        db.commit()
    return len(stale)


def upsert_info_chunk(db: Session, tenant_id: str, text: str) -> None:
    """The extracted business facts become one searchable chunk (address, hours, phone, prices)."""
    if not text:
        db.execute(delete(Chunk).where(Chunk.tenant_id == tenant_id, Chunk.kind == "info"))
        db.commit()
        return
    index_document(db, tenant_id, None, "info:business", "Business information", text, kind="info")


def sync_faq_chunk(db: Session, faq: FAQ) -> None:
    """Published FAQs are searchable chunks; drafts/unpublished ones are removed."""
    key = f"faq:{faq.id}"
    db.execute(delete(Chunk).where(Chunk.tenant_id == faq.tenant_id, Chunk.source_url == key))
    if faq.status == "published":
        content = f"[FAQ]\nQ: {faq.question}\nA: {faq.answer}"
        vec = gemini.embed_documents([content])[0]
        db.add(Chunk(tenant_id=faq.tenant_id, kind="faq", source_url=key, page_title="FAQ",
                     heading=faq.source_url or "", content=content, content_hash=sha256(content),
                     embedding=vec, position=0))
    db.commit()
