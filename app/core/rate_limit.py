"""
Redis-based rate limiter — sliding fixed-window per IP address.

Usage in routes:
    @router.post("/login", dependencies=[Depends(make_rate_limiter(10, 60))])

Arguments:
    limit          — max requests allowed in the window
    window_seconds — window size in seconds
"""

import redis.asyncio as aioredis
from fastapi import Depends, Request

from app.core.exceptions import RateLimitError
from app.core.redis import get_redis


def make_rate_limiter(limit: int, window_seconds: int):
    async def dependency(
        request: Request,
        redis: aioredis.Redis = Depends(get_redis),
    ) -> None:
        ip = request.client.host if request.client else "unknown"
        path = request.url.path.replace("/", "_")
        key = f"rl:{path}:{ip}"

        count = await redis.incr(key)
        if count == 1:
            await redis.expire(key, window_seconds)

        if count > limit:
            ttl = await redis.ttl(key)
            raise RateLimitError(retry_after_seconds=max(ttl, 1))

    return dependency
