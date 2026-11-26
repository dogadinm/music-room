import json

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from app.core.deps import user_from_token
from app.core.errors import AppError
from app.db.session import SessionLocal
from app.models import ActionLog, User
from app.realtime.hub import Connection, authorizers, channel_authorizer, hub

router = APIRouter(tags=["realtime"])

MAX_CHANNELS_PER_SOCKET = 50
UNAUTHORIZED_CLOSE_CODE = 4401


@channel_authorizer("user")
async def _own_user_channel(db, user: User, resource_id: str) -> bool:
    return resource_id == str(user.id)


async def _log(websocket: WebSocket, user: User, action: str, channel: str | None = None) -> None:
    headers = websocket.headers
    async with SessionLocal() as db:
        db.add(
            ActionLog(
                user_id=user.id,
                device_id=(headers.get("x-device-id") or "")[:128] or None,
                platform=(headers.get("x-platform") or "unknown")[:32],
                device_model=(headers.get("x-device-model") or "unknown")[:64],
                app_version=(headers.get("x-app-version") or "unknown")[:32],
                action=f"realtime.{action}",
                method="WS",
                path=websocket.url.path,
                ip=websocket.client.host if websocket.client else None,
                details={"channel": channel} if channel else None,
            )
        )
        await db.commit()


@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    token: str = Query(description="Access token (browsers cannot set headers on WebSockets)"),
) -> None:
    """Realtime push channel.

    Client -> server: ``{"action": "subscribe" | "unsubscribe", "channel": "event:<id>"}``
    or ``{"action": "ping"}``. Server -> client: ``{"type", "channel", "data"}``.
    """
    await websocket.accept()
    async with SessionLocal() as db:
        try:
            user, _ = await user_from_token(db, token)
        except AppError:
            await websocket.close(code=UNAUTHORIZED_CLOSE_CODE)
            return
    await _log(websocket, user, "connect")

    connection = Connection(websocket)
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                message = json.loads(raw)
                action = message["action"]
            except (ValueError, KeyError, TypeError):
                connection.push({"type": "error", "data": {"code": "bad_message"}})
                continue

            if action == "ping":
                connection.push({"type": "pong"})
                continue
            if action not in ("subscribe", "unsubscribe"):
                connection.push({"type": "error", "data": {"code": "unknown_action"}})
                continue

            channel = str(message.get("channel", ""))[:128]
            if action == "unsubscribe":
                hub.unsubscribe(connection, channel)
                connection.push({"type": "unsubscribed", "channel": channel})
                continue

            kind, _, resource_id = channel.partition(":")
            authorize = authorizers.get(kind)
            allowed = False
            if authorize and resource_id and len(connection.channels) < MAX_CHANNELS_PER_SOCKET:
                async with SessionLocal() as db:
                    try:
                        allowed = await authorize(db, user, resource_id)
                    except (ValueError, AppError):
                        allowed = False
            if not allowed:
                connection.push(
                    {"type": "error", "channel": channel, "data": {"code": "forbidden"}}
                )
                continue
            hub.subscribe(connection, channel)
            connection.push({"type": "subscribed", "channel": channel})
            await _log(websocket, user, "subscribe", channel)
    except WebSocketDisconnect:
        pass
    finally:
        hub.drop(connection)
        await connection.close()
