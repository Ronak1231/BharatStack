"""Heading/paragraph-aware chunking: ~500 tokens (~2000 chars) per chunk with overlap."""
import re
from dataclasses import dataclass

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
SENT_SPLIT_RE = re.compile(r"(?<=[.!?।])\s+")


@dataclass
class TextChunk:
    heading: str
    content: str


def _sections(text: str) -> list[tuple[str, str]]:
    """Split markdown-ish text into (heading_path, body) sections."""
    stack: list[tuple[int, str]] = []
    out: list[tuple[str, list[str]]] = [("", [])]
    for line in text.splitlines():
        m = HEADING_RE.match(line)
        if m:
            level, title = len(m.group(1)), m.group(2).strip()
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title))
            out.append((" > ".join(t for _, t in stack), []))
        else:
            out[-1][1].append(line)
    return [(h, "\n".join(b).strip()) for h, b in out if "\n".join(b).strip()]


def _split_long(paragraph: str, max_chars: int) -> list[str]:
    if len(paragraph) <= max_chars:
        return [paragraph]
    parts, cur = [], ""
    for sent in SENT_SPLIT_RE.split(paragraph):
        while len(sent) > max_chars:  # no sentence boundaries: hard split at word boundary
            cut = sent.rfind(" ", 0, max_chars)
            cut = cut if cut > max_chars // 2 else max_chars
            parts.append(sent[:cut].strip())
            sent = sent[cut:].strip()
        if len(cur) + len(sent) + 1 > max_chars and cur:
            parts.append(cur.strip())
            cur = ""
        cur += (" " if cur else "") + sent
    if cur.strip():
        parts.append(cur.strip())
    return parts


def _tail(text: str, overlap: int) -> str:
    if overlap <= 0 or len(text) <= overlap:
        return text if overlap > 0 else ""
    tail = text[-overlap:]
    sp = tail.find(" ")
    return tail[sp + 1:] if 0 <= sp < len(tail) - 1 else tail


def chunk_text(text: str, title: str = "", max_chars: int = 2000, overlap_chars: int = 250,
               min_chars: int = 40) -> list[TextChunk]:
    chunks: list[TextChunk] = []
    for heading, body in _sections(text):
        label = " — ".join(x for x in (title, heading) if x)
        prefix = f"[{label}]\n" if label else ""
        budget = max(200, max_chars - len(prefix))
        # Leave room for the overlap seed so overlap + new text never exceeds the budget.
        piece_limit = max(100, budget - overlap_chars)
        paragraphs: list[str] = []
        for p in re.split(r"\n\s*\n|\n(?=- )", body):
            p = p.strip()
            if p:
                paragraphs.extend(_split_long(p, piece_limit))

        cur, new_chars, last_emitted = "", 0, ""

        def emit():
            nonlocal cur, new_chars, last_emitted
            if new_chars >= min_chars:
                chunks.append(TextChunk(heading, prefix + cur.strip()))
                last_emitted = cur
            cur, new_chars = (_tail(last_emitted, overlap_chars) if new_chars >= min_chars else cur), 0

        for p in paragraphs:
            if cur and len(cur) + len(p) + 2 > budget:
                emit()
            cur += ("\n\n" if cur else "") + p
            new_chars += len(p)
        if new_chars >= min_chars:
            chunks.append(TextChunk(heading, prefix + cur.strip()))
    return chunks
