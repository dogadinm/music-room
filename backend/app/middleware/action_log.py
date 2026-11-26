"""Write one action-log row (platform, device, app version, user, route...) per API call."""

import json
import logging
import time

from starlette.types import ASGIApp, Message, Receive, Scope, Send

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
        try:
            async with SessionLocal() as db:
                db.add(ActionLog(**entry))
                await db.commit()
        except Exception:  # logging must never break the API
            log.exception("could not persist action log")
