"""WebSocket fan-out.

Services publish a message on a channel (``event:<id>``, ``playlist:<id>``, ``device:<id>``,
``user:<id>``) through Redis, so that every API worker receives it and forwards it to the
WebSockets subscribed to that channel locally. Clients never write through the socket:
commands go through REST, the socket only pushes the result.
"""

import asyncio
import contextlib
import json
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocket, WebSocketState

from app.core.redis import get_redis

log = logging.getLogger("musicroom.realtime")

PREFIX = "mr:"
SEND_QUEUE_SIZE = 256

# channel kind -> coroutine(db, user, resource_id) telling whether the user may listen
Authorizer = Callable[[AsyncSession, Any, str], Awaitable[bool]]
authorizers: dict[str, Authorizer] = {}


def channel_authorizer(kind: str):
    def register(fn: Authorizer) -> Authorizer:
        authorizers[kind] = fn
        return fn

    return register


class Connection:
    """One client socket. Outgoing messages go through a queue so sends never interleave."""

    def __init__(self, websocket: WebSocket) -> None:
        self.websocket = websocket
        self.channels: set[str] = set()
        self.queue: asyncio.Queue[str] = asyncio.Queue(maxsize=SEND_QUEUE_SIZE)
        self._writer = asyncio.create_task(self._write())

    async def _write(self) -> None:
        try:
            while True:
                text = await self.queue.get()
                if self.websocket.application_state != WebSocketState.CONNECTED:
                    return
                await self.websocket.send_text(text)
        except Exception:  # client went away
            return

    def push(self, payload: dict | str) -> None:
        text = payload if isinstance(payload, str) else json.dumps(payload, default=str)
        try:
            self.queue.put_nowait(text)
        except asyncio.QueueFull:
            # Slow consumer: drop the socket, the client reconnects and refetches state.
            log.warning("dropping slow websocket client")
            self._writer.cancel()
            asyncio.create_task(self.websocket.close(code=1013))

    async def close(self) -> None:
        self._writer.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._writer


class Hub:
    def __init__(self) -> None:
        self.local: dict[str, set[Connection]] = defaultdict(set)
        self._task: asyncio.Task | None = None
        self._redis: Redis | None = None

    async def start(self, redis: Redis) -> None:
        self._redis = redis
        self._task = asyncio.create_task(self._listen())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        self.local.clear()

    async def _listen(self) -> None:
        assert self._redis is not None
        while True:
            pubsub = self._redis.pubsub()
            try:
                await pubsub.psubscribe(f"{PREFIX}*")
                async for message in pubsub.listen():
                    if message["type"] != "pmessage":
                        continue
                    channel = message["channel"].removeprefix(PREFIX)
                    for connection in list(self.local.get(channel, ())):
                        connection.push(message["data"])
            except asyncio.CancelledError:
                await pubsub.aclose()
                raise
            except Exception:
                log.exception("pub/sub listener crashed, restarting")
                await asyncio.sleep(1)

    def subscribe(self, connection: Connection, channel: str) -> None:
        self.local[channel].add(connection)
        connection.channels.add(channel)

    def unsubscribe(self, connection: Connection, channel: str) -> None:
        subscribers = self.local.get(channel)
        if subscribers is not None:
            subscribers.discard(connection)
            if not subscribers:
                del self.local[channel]
        connection.channels.discard(channel)

    def drop(self, connection: Connection) -> None:
        for channel in list(connection.channels):
            self.unsubscribe(connection, channel)


hub = Hub()


async def publish(channel: str, type_: str, data: Any) -> None:
    """Send ``{"type", "channel", "data"}`` to every subscriber of ``channel`` on every worker."""
    message = json.dumps({"type": type_, "channel": channel, "data": data}, default=str)
    try:
        await get_redis().publish(PREFIX + channel, message)
    except Exception:  # realtime is best effort: the DB already holds the truth
        log.exception("could not publish on %s", channel)
