"""Small fixed-window limiter with Redis sharing and a safe single-worker fallback."""

import os
import time
from collections import defaultdict, deque

from fastapi import HTTPException

_windows: dict[str, deque[float]] = defaultdict(deque)
_redis = None


async def enforce_user_limit(user_id: str, limit: int = 300, window_seconds: int = 60) -> None:
    global _redis
    redis_url = os.getenv("REDIS_URL", "").strip()
    if redis_url:
        try:
            if _redis is None:
                from redis.asyncio import Redis
                _redis = Redis.from_url(redis_url, decode_responses=True, socket_connect_timeout=1, socket_timeout=1)
            key = f"nexus:rate:{user_id}:{int(time.time()) // window_seconds}"
            async with _redis.pipeline(transaction=True) as pipe:
                pipe.incr(key)
                pipe.expire(key, window_seconds + 1)
                result = await pipe.execute()
            if int(result[0]) > limit:
                raise HTTPException(status_code=429, detail="Limite de requisições atingido; tente novamente em um minuto", headers={"Retry-After": str(window_seconds)})
            return
        except HTTPException:
            raise
        except Exception:
            # Keep the API available if optional Redis is temporarily unreachable.
            _redis = None

    now = time.monotonic()
    bucket = _windows[user_id]
    while bucket and bucket[0] <= now - window_seconds:
        bucket.popleft()
    if len(bucket) >= limit:
        raise HTTPException(status_code=429, detail="Limite de requisições atingido; tente novamente em um minuto", headers={"Retry-After": str(window_seconds)})
    bucket.append(now)
