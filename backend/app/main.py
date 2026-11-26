from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as PoolTimeout

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.redis import close_redis, open_redis
from app.middleware.action_log import ActionLogMiddleware, writer
from app.middleware.idempotency import IdempotencyMiddleware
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
    writer.start()
    try:
        yield
    finally:
        await writer.stop()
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
    app.add_middleware(IdempotencyMiddleware)
    app.add_middleware(ActionLogMiddleware)
    app.add_middleware(SecurityMiddleware)
    app.include_router(api_router, prefix="/api/v1")

    @app.exception_handler(PoolTimeout)
    async def _pool_exhausted(request: Request, exc: PoolTimeout) -> JSONResponse:
        return _busy()

    @app.exception_handler(DBAPIError)
    async def _db_error(request: Request, exc: DBAPIError) -> JSONResponse:
        if getattr(exc.orig, "sqlstate", None) == LOCK_NOT_AVAILABLE:
            return _busy()
        raise exc

    return app


LOCK_NOT_AVAILABLE = "55P03"


def _busy() -> JSONResponse:
    return JSONResponse(
        {"detail": {"code": "busy", "message": "Server busy, retry shortly"}},
        status_code=503,
        headers={"Retry-After": "1"},
    )


app = create_app()
