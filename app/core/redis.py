import redis.asyncio as aioredis

from app.core.config import settings

# ── Redis async client (singleton) ────────────────────────────────────────────
redis_client: aioredis.Redis = aioredis.from_url(
    settings.REDIS_URL,
    encoding="utf-8",
    decode_responses=True,
)


async def get_redis() -> aioredis.Redis:
    """FastAPI dependency — returns shared Redis client."""
    return redis_client


async def close_redis() -> None:
    await redis_client.aclose()
