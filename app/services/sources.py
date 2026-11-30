"""Non-website sources: uploaded PDF/DOCX/TXT, public Google Sheets/Docs, PDF bytes from the crawler."""
import csv
import io
import re

import httpx
from docx import Document
from pypdf import PdfReader

from app.services.crawler import BlockedURL


def pdf_to_text(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    pages = []
    for i, page in enumerate(reader.pages[:60], 1):
        t = (page.extract_text() or "").strip()
        if t:
            pages.append(f"## Page {i}\n{t}")
    return "\n\n".join(pages)


def docx_to_text(data: bytes) -> str:
    doc = Document(io.BytesIO(data))
    out = []
    for p in doc.paragraphs:
        if not p.text.strip():
            continue
        m = re.match(r"Heading (\d)", p.style.name or "")
        out.append(("#" * int(m.group(1)) + " " if m else "") + p.text.strip())
    for table in doc.tables:
        rows = [[c.text.strip() for c in r.cells] for r in table.rows]
        if len(rows) > 1:
            out += ["- " + "; ".join(f"{h}: {c}" for h, c in zip(rows[0], r) if c) for r in rows[1:]]
    return "\n\n".join(out)


def file_to_text(filename: str, data: bytes) -> str:
    name = filename.lower()
    if name.endswith(".pdf"):
        return pdf_to_text(data)
    if name.endswith(".docx"):
        return docx_to_text(data)
    if name.endswith((".txt", ".md", ".csv")):
        return data.decode("utf-8", "replace")
    raise ValueError("Unsupported file type. Upload PDF, DOCX or TXT.")


def csv_to_text(raw: str) -> str:
    rows = [r for r in csv.reader(io.StringIO(raw)) if any(c.strip() for c in r)]
    if len(rows) < 2:
        return "\n".join(" | ".join(r) for r in rows)
    head = rows[0]
    return "\n".join("- " + "; ".join(f"{h}: {c}" for h, c in zip(head, r) if c.strip()) for r in rows[1:])


def google_export_url(url: str) -> tuple[str, str]:
    """Convert a shared Google Sheet / Doc link to its export URL. Returns (export_url, 'csv'|'txt')."""
    m = re.search(r"docs\.google\.com/(spreadsheets|document)/d/([\w-]+)", url)
    if not m:
        raise ValueError("Not a Google Sheets/Docs link")
    kind, doc_id = m.groups()
    if kind == "spreadsheets":
        gid = re.search(r"gid=(\d+)", url)
        return (f"https://docs.google.com/spreadsheets/d/{doc_id}/export?format=csv" +
                (f"&gid={gid.group(1)}" if gid else ""), "csv")
    return f"https://docs.google.com/document/d/{doc_id}/export?format=txt", "txt"


def fetch_google_doc(url: str, client: httpx.Client | None = None) -> str:
    export, fmt = google_export_url(url)
    c = client or httpx.Client(timeout=20, follow_redirects=True)
    r = c.get(export)
    if r.status_code != 200 or "accounts.google.com" in str(r.url):
        raise BlockedURL("The Google file is not shared publicly (set 'Anyone with the link can view').")
    return csv_to_text(r.text) if fmt == "csv" else r.text
