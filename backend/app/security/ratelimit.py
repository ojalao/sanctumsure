"""Sliding-window rate limiting.

With REDIS_URL set, counts are shared by every API instance (required in production, where the
API runs as several processes). Without it, an in-process limiter is used for development and tests.
If Redis can't be reached, requests are allowed and the failure is logged: an outage of the limiter
must not lock every church out, and login lockout in the database still protects accounts.
"""
import logging
import time
import uuid
from collections import defaultdict, deque
from threading import Lock

from app.config import get_settings

log = logging.getLogger(__name__)


class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, key: str, limit: int, window_seconds: int = 60) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > window_seconds:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


class RedisRateLimiter:
    """One sorted set per key holding hit timestamps; old hits are trimmed on each call."""

    def __init__(self, url: str, prefix: str = "ss:rl:") -> None:
        import redis
        self._r = redis.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)
        self._prefix = prefix

    def allow(self, key: str, limit: int, window_seconds: int = 60) -> bool:
        k = self._prefix + key
        now = time.time()
        try:
            pipe = self._r.pipeline(transaction=True)
            pipe.zremrangebyscore(k, 0, now - window_seconds)
            pipe.zcard(k)
            _, count = pipe.execute()
            if count >= limit:
                return False
            pipe = self._r.pipeline(transaction=True)
            pipe.zadd(k, {f"{now}:{uuid.uuid4().hex[:8]}": now})
            pipe.expire(k, window_seconds + 1)
            pipe.execute()
            return True
        except Exception:  # noqa: BLE001 - fail open, see module docstring
            log.warning("Rate limiter unavailable; allowing request", exc_info=True)
            return True

    def reset(self) -> None:
        for k in self._r.scan_iter(self._prefix + "*"):
            self._r.delete(k)


def _build():
    url = get_settings().redis_url
    return RedisRateLimiter(url) if url else RateLimiter()


limiter = _build()
