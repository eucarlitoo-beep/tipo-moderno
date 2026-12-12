"""Small fixed-window limiter with Redis sharing and a safe single-worker fallback."""

import os
import time
from collections import deque

from fastapi import HTTPException

_windows: dict[str, tuple[int, deque[float]]] = {}
_last_prune = 0.0
_redis = None


async def enforce_user_limit(
    user_id: str, limit: int = 300, window_seconds: int = 60, *, scope: str = "api",
) -> None:
    global _last_prune, _redis
    redis_url = os.getenv("REDIS_URL", "").strip()
    if redis_url:
        try:
            if _redis is None:
                from redis.asyncio import Redis
                _redis = Redis.from_url(redis_url, decode_responses=True, socket_connect_timeout=1, socket_timeout=1)
            key = f"nexus:rate:{scope}:{user_id}:{window_seconds}:{int(time.time()) // window_seconds}"
            async with _redis.pipeline(transaction=True) as pipe:
                pipe.incr(key)
                pipe.expire(key, window_seconds + 1)
                result = await pipe.execute()
            if int(result[0]) > limit:
                raise HTTPException(status_code=429, detail=f"Limite de requisições atingido; tente novamente em {window_seconds} segundos", headers={"Retry-After": str(window_seconds)})
            return
        except HTTPException:
            raise
        except Exception:
            # Keep the API available if optional Redis is temporarily unreachable.
            _redis = None

    now = time.monotonic()
    if now - _last_prune >= 60:
        for key, (duration, events) in list(_windows.items()):
            while events and events[0] <= now - duration:
                events.popleft()
            if not events:
                _windows.pop(key, None)
        _last_prune = now

    bucket_key = f"{scope}:{user_id}:{window_seconds}"
    _, bucket = _windows.setdefault(bucket_key, (window_seconds, deque()))
    while bucket and bucket[0] <= now - window_seconds:
        bucket.popleft()
    if len(bucket) >= limit:
        raise HTTPException(status_code=429, detail=f"Limite de requisições atingido; tente novamente em {window_seconds} segundos", headers={"Retry-After": str(window_seconds)})
    bucket.append(now)
