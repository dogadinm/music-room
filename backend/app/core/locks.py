"""In-process locks keyed by resource (``playlist:<id>``, ``event:<id>``).

Writes to one playlist/event are serialised by a Postgres row lock. Without this layer,
every concurrent request waits for that row lock *while holding a pooled DB connection*:
under a burst on one hot playlist the pool runs dry and unrelated requests time out.
Queuing here first (no connection held) bounds the DB waiters per resource to the number
of worker processes. The row lock still guarantees correctness across workers.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager


class KeyedLocks:
    def __init__(self) -> None:
        self._locks: dict[str, tuple[asyncio.Lock, int]] = {}

    @asynccontextmanager
    async def hold(self, key: str) -> AsyncIterator[None]:
        lock, users = self._locks.get(key, (None, 0))
        if lock is None:
            lock = asyncio.Lock()
        self._locks[key] = (lock, users + 1)
        try:
            async with lock:
                yield
        finally:
            lock, users = self._locks[key]
            if users <= 1:
                del self._locks[key]
            else:
                self._locks[key] = (lock, users - 1)


resource_locks = KeyedLocks()
