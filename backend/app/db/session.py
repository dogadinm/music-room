from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings

# Tests open the app from several event loops (HTTP client + WebSocket test client),
# so pooled asyncpg connections bound to one loop cannot be reused there.
_engine_kwargs: dict = (
    {"poolclass": NullPool} if settings.env == "test" else {"pool_size": 20, "max_overflow": 20}
)

engine = create_async_engine(settings.database_url, pool_pre_ping=True, **_engine_kwargs)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session
