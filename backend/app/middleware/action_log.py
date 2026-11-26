"""Write one action-log row (platform, device, app version, user, route...) per API call."""

import asyncio
import contextlib
import json
import logging
import time

from sqlalchemy import insert
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import settings
from app.db.session import SessionLocal
from app.models import ActionLog

log = logging.getLogger("musicroom.actions")

SKIPPED_PATHS = {"/api/v1/health"}


def _headers(scope: Scope) -> dict[str, str]:
    return {k.decode().lower(): v.decode(errors="replace") for k, v in scope.get("headers", [])}


def _action_name(scope: Scope) -> str:
    route = scope.get("route")
    if route is None:
        return "unknown"
    tags = getattr(route, "tags", None) or []
    name = getattr(route, "name", "unknown")
    return f"{tags[0]}.{name}" if tags else name


class ActionLogMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if scope["type"] != "http" or not path.startswith("/api/") or path in SKIPPED_PATHS:
            await self.app(scope, receive, send)
            return

        started = time.perf_counter()
        status: dict[str, int | None] = {"code": None}
        scope.setdefault("state", {})

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            await self._record(scope, status["code"], time.perf_counter() - started)

    async def _record(self, scope: Scope, status_code: int | None, elapsed: float) -> None:
        headers = _headers(scope)
        client = scope.get("client")
        state = scope.get("state", {})
        entry = {
            "user_id": state.get("user_id"),
            "device_id": headers.get("x-device-id", "")[:128] or None,
            "platform": headers.get("x-platform", "unknown")[:32],
            "device_model": headers.get("x-device-model", "unknown")[:64],
            "app_version": headers.get("x-app-version", "unknown")[:32],
            "action": _action_name(scope)[:128],
            "method": scope.get("method", "")[:8],
            "path": scope.get("path", "")[:512],
            "status_code": status_code,
            "duration_ms": int(elapsed * 1000),
            "ip": client[0][:64] if client else None,
        }
        log.info(json.dumps(entry, default=str))
        await writer.add(entry)


class ActionLogWriter:
    """Buffers log rows and inserts them in batches from a background task.

    One INSERT for hundreds of rows instead of one extra DB connection per API call.
    In tests (``immediate=True``) rows are written synchronously so they can be asserted.
    """

    FLUSH_EVERY_SECONDS = 0.5
    MAX_BATCH = 500
    MAX_BUFFER = 50_000

    def __init__(self) -> None:
        self.buffer: list[dict] = []
        self.immediate = settings.env == "test"
        self._task: asyncio.Task | None = None

    async def add(self, entry: dict) -> None:
        if self.immediate:
            await self._insert([entry])
        elif len(self.buffer) < self.MAX_BUFFER:  # under extreme load, drop instead of OOM
            self.buffer.append(entry)

    def start(self) -> None:
        if not self.immediate:
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        await self.flush()

    async def _run(self) -> None:
        while True:
            await asyncio.sleep(self.FLUSH_EVERY_SECONDS)
            await self.flush()

    async def flush(self) -> None:
        while self.buffer:
            batch, self.buffer = self.buffer[: self.MAX_BATCH], self.buffer[self.MAX_BATCH :]
            await self._insert(batch)

    async def _insert(self, rows: list[dict]) -> None:
        try:
            async with SessionLocal() as db:
                await db.execute(insert(ActionLog), rows)
                await db.commit()
        except Exception:  # logging must never break the API
            log.exception("could not persist %d action log rows", len(rows))


writer = ActionLogWriter()
