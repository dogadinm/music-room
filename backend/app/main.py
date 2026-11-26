from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.redis import close_redis, open_redis
from app.middleware.action_log import ActionLogMiddleware
from app.middleware.security import SecurityMiddleware
from app.realtime.hub import hub

DESCRIPTION = """
Music Room back-end. The back-end is the single source of truth; mobile and web
clients are remote controls on top of this API.

* **REST + JSON** for every command and query.
* **WebSocket** (`/api/v1/ws`) only pushes changes to subscribed clients.
* Every request should carry `X-Platform`, `X-Device-Model`, `X-App-Version` and
  `X-Device-Id` headers: they are written to the action log.
"""


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    redis = await open_redis()
    await hub.start(redis)
    try:
        yield
    finally:
        await hub.stop()
        await close_redis()


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=DESCRIPTION,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(ActionLogMiddleware)
    app.add_middleware(SecurityMiddleware)
    app.include_router(api_router, prefix="/api/v1")
    return app


app = create_app()
