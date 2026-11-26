"""Process-wide Redis client, opened and closed by the application lifespan."""

from redis.asyncio import Redis

from app.core.config import settings

_client: Redis | None = None


async def open_redis() -> Redis:
    global _client
    _client = Redis.from_url(settings.redis_url, decode_responses=True)
    return _client


async def close_redis() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


def get_redis() -> Redis:
    if _client is None:
        raise RuntimeError("Redis is not initialised (application lifespan not started)")
    return _client
