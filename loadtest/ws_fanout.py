"""Open N WebSockets on the load-test event and measure how long a vote takes to reach them all.

    cd backend && uv run python ../loadtest/ws_fanout.py --sockets 1000
"""

import argparse
import asyncio
import json
import random
import statistics
import time
from pathlib import Path

import httpx
import websockets

SEED = json.loads((Path(__file__).resolve().parent / "results" / "seed.json").read_text())


async def token(http: httpx.AsyncClient, index: int) -> str:
    r = await http.post(
        "/api/v1/auth/login",
        json={"email": f"loadtest{index}@example.com", "password": SEED["password"]},
    )
    r.raise_for_status()
    return r.json()["access_token"]


async def listener(url: str, ready: asyncio.Event, received: list[float], go: asyncio.Event):
    async with websockets.connect(url, max_queue=None) as ws:
        await ws.send(json.dumps({"action": "subscribe", "channel": f"event:{SEED['event_id']}"}))
        assert json.loads(await ws.recv())["type"] == "subscribed"
        ready.set()
        await go.wait()
        while True:
            message = json.loads(await ws.recv())
            if message["type"] == "event.queue":
                received.append(time.perf_counter())
                return


async def main(host: str, sockets: int) -> None:
    ws_host = host.replace("http", "ws", 1)
    async with httpx.AsyncClient(base_url=host, timeout=30) as http:
        tokens = [await token(http, i % SEED["users"]) for i in range(min(sockets, 50))]
        received: list[float] = []
        go = asyncio.Event()
        readies = []
        tasks = []
        for i in range(sockets):
            ready = asyncio.Event()
            readies.append(ready)
            url = f"{ws_host}/api/v1/ws?token={tokens[i % len(tokens)]}"
            tasks.append(asyncio.create_task(listener(url, ready, received, go)))
            if i % 100 == 99:
                await asyncio.sleep(0.2)
        await asyncio.wait_for(asyncio.gather(*(r.wait() for r in readies)), 120)
        print(f"{sockets} sockets subscribed")

        go.set()
        headers = {"Authorization": f"Bearer {tokens[0]}"}
        started = time.perf_counter()
        r = await http.post(
            f"/api/v1/events/{SEED['event_id']}/tracks",
            json={"track_id": random.choice(SEED["track_ids"])},
            headers=headers,
        )
        r.raise_for_status()
        await asyncio.wait_for(asyncio.gather(*tasks), 60)
        delays = sorted((t - started) * 1000 for t in received)
        print(
            f"delivered to {len(delays)}/{sockets}: "
            f"median {statistics.median(delays):.0f} ms, "
            f"p95 {delays[int(len(delays) * 0.95) - 1]:.0f} ms, max {delays[-1]:.0f} ms"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="http://localhost:8000")
    parser.add_argument("--sockets", type=int, default=500)
    args = parser.parse_args()
    asyncio.run(main(args.host, args.sockets))
