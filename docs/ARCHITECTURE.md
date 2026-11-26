# Architecture

```
 Flutter app (Android / iOS / Web)          "remote control" only, no business logic
        │  REST + JSON (commands, queries)        ▲ WebSocket (push of changes)
        ▼                                         │
 ┌───────────────────────── FastAPI (N Uvicorn workers) ─────────────────────────┐
 │ middleware: security headers, body limit, action log (platform/device/version) │
 │ api/v1: auth · me · users · friends · devices · delegation · events ·          │
 │         playlists · music · logs · ws                                         │
 │ services: business rules (licenses, ordering, votes) · realtime hub           │
 └──────────────┬───────────────────────────────┬───────────────────┬────────────┘
                │ SQLAlchemy 2 (asyncpg)         │ redis-py          │ httpx
                ▼                                ▼                   ▼
          PostgreSQL 16                    Redis 7               Deezer API
   source of truth, constraints,   pub/sub between workers,   catalog + 30 s previews
   row locks, transactions          rate limits, caches,       (metadata only)
                                    device player state
```

## Technology choices

| Need | Choice | Why | Alternatives considered |
|---|---|---|---|
| Back-end framework | **FastAPI** | async I/O (lots of concurrent, mostly waiting connections), Pydantic validation of every input, **OpenAPI/Swagger generated from the code** so docs never drift, native WebSockets | Django REST (sync by default, heavier), Node/NestJS (team knows Python better), Go (faster, slower to write) |
| Database | **PostgreSQL** | the concurrency rules of the subject need real transactions, `SELECT … FOR UPDATE`, unique and partial unique indexes, `INSERT … ON CONFLICT`; JSONB for profile sections | MongoDB (weaker multi-document transactions), Firebase (rules engine would "do the work" and hide the concurrency handling we must show) |
| Shared state between workers | **Redis** | pub/sub to fan out WebSocket messages from any worker, atomic counters (rate limits, command sequence numbers), short-lived caches | Postgres LISTEN/NOTIFY (works, but adds DB load) |
| Realtime | **WebSocket** push-only | votes and playlist edits must appear immediately on every phone; commands still go through REST so they are validated, logged and documented in one place | SSE (one-way only but no binary/ping control), polling (wasteful, laggy) |
| Mobile | **Flutter** | one code base for Android, iOS and the responsive Web bonus; mature Google/Facebook sign-in, audio, BLE plugins | React Native, native Kotlin/Swift (two code bases) |
| Music | **Deezer public API** | free, no key, search + 30 s MP3 previews. The SDK does not do our work: queues, votes, ordering, licenses and delegation are all ours | Spotify (playback needs Premium + SDK that controls everything), YouTube (ToS for audio-only) |

## Data model

```
users ─┬─< social_accounts          (provider, provider_uid) unique
       ├─< refresh_tokens            family_id for rotation / reuse detection
       ├─< email_tokens              verify | reset, single use, hashed
       ├─< devices ─┬─< delegations  one license per (device, friend)
       │            └ player state   (Redis)
       ├─< friendships               one row per unordered pair (unique least/greatest)
       ├─< events ─┬─< event_members
       │           └─< event_tracks ─< votes   PK(track, user)
       └─< playlists ─┬─< playlist_members
                      └─< playlist_items       position = fractional index
action_logs                           every API call and UI event
```

Profile sections (`public_info`, `friends_info`, `private_info`, `music_preferences`) are JSONB
columns validated by strict Pydantic schemas (unknown keys rejected). `GET /users/{id}`
filters them according to the relation (self / friend / other).

## Visibility and licenses

| | Visibility | License |
|---|---|---|
| Event (Track Vote) | `public` (default): everyone finds it. `private`: only invited users; others get **404** (existence not leaked) | `everyone` (default) · `invited`: owner + invited · `geo_time`: within `radius_m` of the event **and** between `vote_starts_at` and `vote_ends_at` (distance by haversine) |
| Playlist (Editor) | same as events | `everyone` (default) · `invited` |
| Device (Delegation) | private to its owner | one `delegation` row per (device, friend) with `can_play_pause`, `can_skip`, `can_volume`, optional `expires_at`; only for friends, void as soon as the friendship ends |

## Concurrency (the core of the subject)

### Track Vote: many people vote for different or the same tracks

* **One vote per user and track** is the primary key of `votes`: a double vote is impossible
  at database level, whatever the timing. Voting is `INSERT … ON CONFLICT DO NOTHING`, so
  it is idempotent (a retried request does not count twice).
* The score is updated **in the same transaction** with
  `UPDATE event_tracks SET score = score + 1 WHERE id = … AND status = 'queued'`: an atomic
  increment, no read-modify-write. If the track started playing in between, 0 rows are updated →
  rollback → `409 track_not_queued`.
* **Same track suggested twice at the same time**: a partial unique index
  `(event_id, track_id) WHERE status = 'queued'` lets only one insert win. The other one
  becomes a vote for the existing row.
* **Order** is deterministic for everyone: `score DESC, created_at ASC, id ASC`.
* **Next track**: the owner's player sends `expected_current_id`. The event row is locked
  (`FOR UPDATE`), so two simultaneous "next" calls are serialised and the stale one gets
  `409 stale_current_track` instead of skipping two tracks.
* Tested with 25 users + 10 duplicates voting at the same instant, and 10 simultaneous
  suggestions of one track (`tests/test_events.py`).

### Playlist Editor: several people move the same or different tracks

* Operations name **items by id, never by index**: "move item X after item Y". An index
  changes as soon as somebody else edits; an id does not.
* Positions are **fractional indexes** (`app/services/ordering.py`): a key strictly between
  two neighbours always exists. A move or insert rewrites **one row**, nothing is renumbered.
* Every edit of one playlist runs in a transaction that first locks the playlist row
  (`SELECT … FOR UPDATE`): edits are **applied one after the other against fresh
  neighbours**, the playlist `version` is incremented, then the operation is broadcast.
* Same track moved by two users → both moves are applied in arrival order; the last one wins
  and **every client converges** to the server state. Different tracks → both apply.
  Item or anchor deleted meanwhile → explicit `409 item_gone / anchor_gone`, the client
  refetches.
* Clients apply broadcast operations by `position` key. If a `version` is skipped (missed
  message, reconnect), they reload the playlist.
* Tested with 8 users moving the same track to 8 places at once, 5 users moving different
  tracks, 6 concurrent inserts at the same spot (`tests/test_playlists.py`).

### Control Delegation: several friends press buttons

Every command gets a per-device **monotonic sequence number** (`INCR` in Redis). The player
executes commands in that order and ignores anything older than the last applied one.

### Not holding resources while waiting

The load test showed that requests waiting for a hot row lock must not hold a pooled DB
connection (see LOADTEST.md). Authentication returns its connection immediately. Writes to one
playlist or event first queue on an in-process lock (`app/core/locks.py`) and only then open
their transaction, with a `lock_timeout` → `503 busy`.

## Realtime protocol

See [API.md](API.md#websocket).

## Code layout

```
backend/app/
  api/v1/        HTTP + WebSocket routes (thin: validation, permissions, transactions)
  core/          settings, security (argon2, JWT), deps (auth), rate limit, locks, errors
  db/            engine/session, declarative base
  models/        SQLAlchemy tables
  schemas/       Pydantic request/response models (= the API contract in Swagger)
  services/      business rules: events, playlists, ordering, friends, catalog, mailer, social
  realtime/hub   WebSocket fan-out through Redis
  middleware/    action log, security headers / body limit
backend/alembic  migrations (one per stage)
backend/tests    pytest against real Postgres + Redis
```
