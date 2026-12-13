"""Lightweight security middleware and in-memory rate limiting helpers (Phase 13)."""

from collections import defaultdict, deque
import threading
import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach standard defense-in-depth HTTP security headers to all API responses."""

    async def dispatch(self, request: Request, call_next) -> Response:  # type: ignore[override]
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        return response


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter for auth and sensitive endpoints."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def check_and_record(
        self,
        key: str,
        *,
        max_attempts: int,
        window_seconds: int,
    ) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds) for the supplied bucket key."""
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= max_attempts:
                retry_after = max(1, int(window_seconds - (now - bucket[0])) + 1)
                return False, retry_after
            bucket.append(now)
            return True, 0

    def reset(self, key_prefix: str | None = None) -> None:
        """Reset rate-limit state (primarily for deterministic test isolation)."""
        with self._lock:
            if key_prefix is None:
                self._buckets.clear()
            else:
                for key in list(self._buckets):
                    if key.startswith(key_prefix):
                        del self._buckets[key]


login_rate_limiter = SlidingWindowRateLimiter()
bootstrap_rate_limiter = SlidingWindowRateLimiter()
