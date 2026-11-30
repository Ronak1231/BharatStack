"""Small shared text helpers (phones, emails, hashing, language sniffing)."""
import hashlib
import re

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_CANDIDATE_RE = re.compile(r"(?<![\w.])\+?\d[\d\s\-().]{8,18}\d(?![\w])")
_BAD_EMAIL_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".css", ".js")
_BAD_EMAIL_DOMAINS = ("sentry.io", "wixpress.com", "example.com", "domain.com")


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_phone(raw: str) -> str | None:
    """Return a cleaned phone number (digits with optional leading +) or None if implausible."""
    if not raw:
        return None
    digits = re.sub(r"\D", "", raw)
    if digits.startswith("00"):
        digits = digits[2:]
    if not 10 <= len(digits) <= 13:
        return None
    if len(set(digits)) <= 2:  # 0000000000, 1111111111
        return None
    return ("+" if raw.strip().startswith(("+", "00")) or len(digits) > 10 else "") + digits


def find_phones(text: str) -> list[str]:
    out: list[str] = []
    for m in _PHONE_CANDIDATE_RE.finditer(text or ""):
        p = normalize_phone(m.group(0))
        # Skip things that look like dates / pincodes+numbers / long ids
        if p and p not in out and not re.fullmatch(r"\d{4}[-/.]\d{2}[-/.]\d{2}", m.group(0).strip()):
            out.append(p)
    return out


def find_emails(text: str) -> list[str]:
    out: list[str] = []
    for m in _EMAIL_RE.findall(text or ""):
        low = m.lower()
        if low.endswith(_BAD_EMAIL_SUFFIXES) or low.split("@")[-1] in _BAD_EMAIL_DOMAINS:
            continue
        if low not in out:
            out.append(low)
    return out


def has_devanagari(text: str) -> bool:
    return bool(re.search(r"[\u0900-\u097F]", text or ""))


_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_user_text(text: str, max_len: int = 1000) -> str:
    return _CTRL_RE.sub("", text or "").strip()[:max_len]
