"""Idempotency keys for writes (offline mode bonus).

An app that was offline replays its queued operations when the network is back. If the
connection drops after the server applied an operation but before the app got the answer, the
app sends it again. With the same ``Idempotency-Key`` header the server returns the stored
answer instead of applying the operation twice.

Stored per user for 24 h in Redis. A second request with a key that is still being processed
gets ``409 idempotency_in_progress``. 5xx answers are not stored, so they can be retried.
"""

import base64
import hashlib
import json

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.redis import get_redis
from app.core.security import decode_access_token

TTL_SECONDS = 24 * 3600
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
MAX_KEY_LENGTH = 128


def _json(status: int, body: dict, extra: list[tuple[bytes, bytes]] | None = None) -> list:
    return [
        {
            "type": "http.response.start",
            "status": status,
            "headers": [(b"content-type", b"application/json"), *(extra or [])],
        },
        {"type": "http.response.body", "body": json.dumps(body).encode()},
    ]


class IdempotencyMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("method") not in WRITE_METHODS:
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers", []))
        key = headers.get(b"idempotency-key", b"").decode(errors="replace").strip()
        auth = headers.get(b"authorization", b"").decode(errors="replace")
        payload = decode_access_token(auth[7:]) if auth.lower().startswith("bearer ") else None
        if not key or payload is None:
            await self.app(scope, receive, send)
            return
        if len(key) > MAX_KEY_LENGTH:
            for message in _json(400, {"detail": {"code": "invalid_idempotency_key"}}):
                await send(message)
            return

        fingerprint = hashlib.sha256(f"{scope['method']} {scope['path']}".encode()).hexdigest()
        redis_key = f"idem:{payload['sub']}:{key}"
        redis = get_redis()
        claimed = await redis.set(
            redis_key, json.dumps({"state": "pending"}), nx=True, ex=TTL_SECONDS
        )
        if not claimed:
            stored = json.loads(await redis.get(redis_key) or '{"state": "pending"}')
            if stored.get("state") == "pending":
                messages = _json(
                    409,
                    {"detail": {"code": "idempotency_in_progress", "message": "Retry later"}},
                )
            elif stored.get("fingerprint") != fingerprint:
                messages = _json(
                    422,
                    {"detail": {"code": "idempotency_key_reused", "message": "Key reused"}},
                )
            else:
                messages = [
                    {
                        "type": "http.response.start",
                        "status": stored["status"],
                        "headers": [
                            (b"content-type", stored["content_type"].encode()),
                            (b"idempotent-replayed", b"true"),
                        ],
                    },
                    {"type": "http.response.body", "body": base64.b64decode(stored["body"])},
                ]
            for message in messages:
                await send(message)
            return

        captured: dict = {"status": 500, "content_type": "application/json", "body": b""}

        async def capture(message: Message) -> None:
            if message["type"] == "http.response.start":
                captured["status"] = message["status"]
                for name, value in message.get("headers", []):
                    if name.lower() == b"content-type":
                        captured["content_type"] = value.decode()
            elif message["type"] == "http.response.body":
                captured["body"] += message.get("body", b"")
            await send(message)

        try:
            await self.app(scope, receive, capture)
        finally:
            if captured["status"] >= 500:
                await redis.delete(redis_key)
            else:
                record = {
                    "state": "done",
                    "fingerprint": fingerprint,
                    "status": captured["status"],
                    "content_type": captured["content_type"],
                    "body": base64.b64encode(captured["body"]).decode(),
                }
                await redis.set(redis_key, json.dumps(record), ex=TTL_SECONDS)
