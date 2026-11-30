"""In-memory sliding-window rate limiter (fine for one free-tier instance)."""
import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, Request


class RateLimiter:
    def __init__(self, max_calls: int, window_seconds: int = 60):
        self.max_calls, self.window = max_calls, window_seconds
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = Lock()

    def check(self, key: str) -> bool:
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.max_calls:
                return False
            q.append(now)
            if len(self.hits) > 20000:  # crude memory guard
                self.hits.clear()
            return True


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "unknown")


def enforce(limiter: RateLimiter, key: str) -> None:
    if not limiter.check(key):
        raise HTTPException(429, "Too many requests. Please slow down and try again in a minute.")
