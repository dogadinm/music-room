"""Fixed-window rate limiter backed by Redis (shared by every API worker)."""

from fastapi import Request

from app.core.errors import AppError
from app.core.redis import get_redis


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def hit(key: str, limit: int, window_seconds: int) -> None:
    redis = get_redis()
    full_key = f"rl:{key}"
    async with redis.pipeline(transaction=True) as pipe:
        pipe.incr(full_key)
        pipe.expire(full_key, window_seconds, nx=True)
        count, _ = await pipe.execute()
    if count > limit:
        ttl = await redis.ttl(full_key)
        raise AppError(429, "rate_limited", f"Too many requests, retry in {max(ttl, 1)} s")


def rate_limit(name: str, limit: int, window_seconds: int = 60):
    """Dependency factory: limit a route per client IP."""

    async def dependency(request: Request) -> None:
        await hit(f"{name}:{client_ip(request)}", limit, window_seconds)

    return dependency
