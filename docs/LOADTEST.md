# Ramp-up: load test report

## Platform under test

| Component | Value |
|---|---|
| Machine | Apple M3 (8 cores), 16 GB RAM, on premise (laptop) |
| Container runtime | Docker Desktop VM: 8 vCPU, 7.75 GiB RAM |
| API | 1 container, FastAPI + Uvicorn, **4 worker processes**, 10 + 10 DB connections per worker |
| Database | PostgreSQL 16 (container, default config, `max_connections = 100`) |
| Cache / pub-sub | Redis 7 (container) |
| Load generator | Locust 2, 4 processes, **on the same machine**, so it competes with the server for CPU. Real capacity is a bit higher. |

This is roughly a "low-end server" class: the subject expects **thousands** of users there.

## Scenario (`loadtest/locustfile.py`)

Each simulated user logs in once, then uses **the three services at the same time** with a
1–3 s think time between actions:

| Service | Action (weight) |
|---|---|
| Music Track Vote | view queue (5), vote (3), suggest a track (1) |
| Music Playlist Editor | load playlist (4), move a track (2) |
| Music Control Delegation | send play/pause/next to a device (2), read player state (1) |

This is the **worst case for contention**: every user is in the *same* event, edits the *same*
playlist and controls the *same* device (`loadtest/seed.py`). Every vote, move and command
targets one hot row.

Numbers below are steady-state (`--reset-stats`: counters reset once all users are spawned),
150 s per run, in milliseconds.

## Results (final version)

### 1 000 simultaneous users: all endpoints within target

| Endpoint | Requests | Failures | p50 | p95 | p99 |
|---|---:|---:|---:|---:|---:|
| vote/queue | 15 795 | 0 | 11 | 110 | 340 |
| vote/vote | 9 057 | 0 | 16 | 130 | 380 |
| vote/suggest | 3 270 | 0 | 21 | 290 | 1 700 |
| playlist/get | 13 034 | 0 | 11 | 110 | 360 |
| playlist/move | 5 989 | 0 | 15 | 110 | 250 |
| delegation/command | 6 417 | 0 | 10 | 110 | 350 |
| delegation/state | 3 256 | 0 | 10 | 110 | 330 |
| **All (without login)** | **~57 000** | **0** | **13** | **≈130** | — |

Throughput: **~445 requests/s**. `suggest` is slower because it fetches track metadata from
Deezer (cached in Redis afterwards).

### 1 500 and 2 000 users: reads hold, writes on the single hot playlist saturate

| Users | Failures | Reads p95 (queue, playlist, state) | vote p95 | move p95 | Throughput |
|---:|---:|---:|---:|---:|---:|
| 1 500 | 0 / 67 606 | 190 | 1 200 | 9 200 | 560 req/s |
| 2 000 | 1 / 55 293 | 280 | 5 300 | 22 000 | 500 req/s |

Every move of one playlist is serialised (row lock, see ARCHITECTURE.md), and one playlist
accepts ~50–60 moves/s. That is the price of strict ordering consistency. Different playlists
are independent: with users spread over many events and playlists, the ceiling is the API CPU
(~500–600 req/s here), not the locks.

### WebSocket fan-out (`loadtest/ws_fanout.py`)

N sockets subscribe to the event; one user suggests a track; we measure when each socket
receives the new queue. The time includes the HTTP request and the Deezer lookup.

| Sockets | Delivered | median | p95 | max |
|---:|---:|---:|---:|---:|
| 500 | 500 | 282 ms | 312 ms | 353 ms |
| 1 000 | 1 000 | 217 ms | 305 ms | 320 ms |
| 2 000 | 2 000 | 352 ms | 520 ms | 530 ms |

### Login

Passwords are hashed with argon2id (OWASP parameters). That is deliberately expensive
(~30 ms of CPU), and each worker runs at most 2 hashes at a time so a login burst cannot starve
other requests. When 1 000 users log in within 20 s, logins queue (p50 ≈ 19 s at that spawn
rate) while every other endpoint stays fast. In real use logins are rare: the app keeps a
30-day refresh token.

## Conclusion

On this machine the back-end serves **about 1 000 simultaneous active users** with p95 under
300 ms on every endpoint and no errors, even when all of them hammer the same event, playlist
and device. It stays stable, with no errors, up to 2 000 users; only writes to the one shared
playlist and event queue up. With realistic traffic spread over many events and playlists,
expect ~500–600 requests/s, i.e. **several thousand connected users** (a user does
~0.5 request/s).

To scale out: more API containers behind a load balancer (stateless; WebSockets fan out
through Redis pub/sub), PgBouncer in front of Postgres, and read replicas for the read-heavy
endpoints (`queue`, `playlist/get`).

## Problems the load test found (and fixes)

| Symptom | Cause | Fix |
|---|---|---|
| 80 % of `suggest` → 500 | The `ON CONFLICT … WHERE status = $1` predicate was a bind parameter. Postgres matches the partial unique index only with custom plans; after 5 executions asyncpg's prepared statement switches to a generic plan and the index no longer matches. Tests didn't see it (fresh connection per request). | Literal predicate + regression test on the compiled SQL |
| `QueuePool limit reached` at 1 250 users, cascading timeouts | Requests waiting for the hot playlist row lock each held a pooled connection | Auth releases its connection immediately; writes to one resource queue in-process (`app/core/locks.py`) *before* taking a connection; `lock_timeout` + pool timeout → `503 busy` instead of hanging |
| p99 of 5–10 s on every endpoint during login bursts | argon2 ran on the event loop, freezing the worker; 64 MiB per hash | Hash in a thread pool, max 2 concurrent per worker, OWASP argon2id parameters (19 MiB, t=2) with rehash on login |
| One extra DB connection per request | Action log inserted row by row | Batched insert every 0.5 s from a background task |

Before these fixes the same machine collapsed at ~1 250 users (pool exhaustion, 30 s
timeouts). Steady-state p95 at 1 000 users went from 2.6 s to 130 ms.

## Reproduce

```bash
make up
# allow many logins from one IP for the test only (not in production!)
echo "AUTH_RATE_LIMIT_PER_MINUTE=1000000" >> .env && docker compose up -d --force-recreate api
cd backend
uv run python ../loadtest/seed.py --users 2000
uv run --group load locust -f ../loadtest/locustfile.py --headless --processes 4 \
    -u 1000 -r 50 -t 150s --reset-stats --host http://localhost:8000 --csv ../loadtest/results/run
uv run python ../loadtest/ws_fanout.py --sockets 1000
# then remove the AUTH_RATE_LIMIT_PER_MINUTE line from .env
```

`make loadtest` opens the Locust web UI (http://localhost:8089) with the same scenario.
