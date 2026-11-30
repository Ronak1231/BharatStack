"""Thin Gemini wrapper: retries with exponential backoff, JSON helpers, batched embeddings.

Other modules call `gemini.generate_text` / `gemini.embed_texts` through the module so tests can
monkeypatch them.
"""
import json
import logging
import math
import random
import re
import time

import httpx
from google import genai
from google.genai import errors, types

from app.config import get_settings

log = logging.getLogger(__name__)
_client: genai.Client | None = None
RETRYABLE = {429, 500, 502, 503, 504}


class GeminiUnavailable(Exception):
    """Raised when Gemini cannot answer (quota, outage, missing key). Callers show a friendly fallback."""


def _get_client() -> genai.Client:
    global _client
    key = get_settings().gemini_api_key
    if not key:
        raise GeminiUnavailable("GEMINI_API_KEY is not set")
    if _client is None:
        _client = genai.Client(api_key=key)
    return _client


def _with_retry(fn, attempts: int = 4, base_delay: float = 1.5):
    for i in range(attempts):
        try:
            return fn()
        except errors.APIError as e:
            code = getattr(e, "code", None)
            if code in RETRYABLE and i < attempts - 1:
                wait = base_delay * (2 ** i) + random.random()
                log.warning("Gemini %s, retry %d in %.1fs", code, i + 1, wait)
                time.sleep(wait)
                continue
            raise GeminiUnavailable(f"Gemini API error {code}: {getattr(e, 'message', e)}") from e
        except (httpx.HTTPError, OSError) as e:
            if i < attempts - 1:
                time.sleep(base_delay * (2 ** i))
                continue
            raise GeminiUnavailable(f"Network error talking to Gemini: {e}") from e
    raise GeminiUnavailable("Gemini retries exhausted")


def generate_text(prompt: str, system: str = "", json_mode: bool = False,
                  temperature: float = 0.3, max_tokens: int = 1024) -> str:
    s = get_settings()
    cfg: dict = {"temperature": temperature, "max_output_tokens": max_tokens}
    if system:
        cfg["system_instruction"] = system
    if json_mode:
        cfg["response_mime_type"] = "application/json"
    # Disable thinking tokens on models that support ThinkingConfig (flash thinking models).
    # gemini-2.5-flash and gemini-2.0-flash-thinking support this; plain flash models ignore it safely.
    thinking_models = ("2.5-flash", "2.0-flash-thinking", "flash-thinking")
    if any(m in s.gemini_chat_model for m in thinking_models):
        cfg["thinking_config"] = types.ThinkingConfig(thinking_budget=0)

    def call():
        resp = _get_client().models.generate_content(
            model=s.gemini_chat_model, contents=prompt, config=types.GenerateContentConfig(**cfg))
        return resp.text or ""

    return _with_retry(call)


def _normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def embed_texts(texts: list[str], task_type: str = "RETRIEVAL_DOCUMENT") -> list[list[float]]:
    s = get_settings()
    out: list[list[float]] = []
    for i in range(0, len(texts), 90):  # API limit is 100 inputs per request
        batch = texts[i:i + 90]

        def call(batch=batch):
            resp = _get_client().models.embed_content(
                model=s.gemini_embed_model, contents=batch,
                config=types.EmbedContentConfig(task_type=task_type, output_dimensionality=s.embed_dim))
            return [_normalize(list(e.values)) for e in resp.embeddings]

        out.extend(_with_retry(call))
    return out


def embed_documents(texts: list[str]) -> list[list[float]]:
    return embed_texts(texts, "RETRIEVAL_DOCUMENT") if texts else []


def embed_query(text: str) -> list[float]:
    return embed_texts([text], "RETRIEVAL_QUERY")[0]


def parse_json_loose(raw: str):
    """Parse model JSON even if wrapped in ```json fences or surrounded by prose. Returns None on failure."""
    if not raw:
        return None
    txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.I)
    try:
        return json.loads(txt)
    except json.JSONDecodeError:
        pass
    for open_c, close_c in (("{", "}"), ("[", "]")):
        a, b = txt.find(open_c), txt.rfind(close_c)
        if a != -1 and b > a:
            try:
                return json.loads(txt[a:b + 1])
            except json.JSONDecodeError:
                continue
    return None
