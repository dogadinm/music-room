# Music Room

Collaborative music application: live track voting at events, real-time
multi-user playlist editing and delegation of music control between friends.

| Part | Stack |
|---|---|
| Back-end | Python 3.12, FastAPI, PostgreSQL 16, Redis 7, SQLAlchemy 2 (async), Alembic |
| Realtime | WebSocket + Redis pub/sub |
| Mobile / Web | Flutter (Android, iOS, responsive Web) |
| Music catalog | Deezer public API (search + 30 s previews) |

## Quick start

Requirements: Docker, [uv](https://docs.astral.sh/uv/), GNU make, Flutter 3.50+ (for the app).

```bash
make install   # creates .env with random secrets, downloads every dependency
make up        # API on http://localhost:8000, Mailpit (dev mailbox) on http://localhost:8025
```

* Swagger UI: http://localhost:8000/docs
* ReDoc: http://localhost:8000/redoc

Development:

```bash
make dev       # Postgres/Redis/Mailpit in Docker, API locally with auto-reload
make test      # back-end tests
make lint
make help      # every target
```

Mobile / web app (see [mobile/README.md](mobile/README.md) for social login setup):

```bash
make mobile-run   # phone or emulator (settings from mobile/.env)
make web          # responsive web build on http://localhost:8090
make mobile-test  # flutter analyze + tests
```

Secrets live only in `.env` and `mobile/.env` (git-ignored). `.env.example` files list every
variable.

## Features

| Subject | Where |
|---|---|
| Accounts: e-mail + validation, password reset, Google / Facebook sign-up and linking | `backend/app/api/v1/auth.py`, `me.py` · app: Login, Profile |
| Profile: public / friends-only / private info, music preferences | `me.py`, `users.py` · app: Profile → Edit |
| Music Track Vote (visibility, licenses incl. place + time window) | `events.py` · app: Events |
| Music Playlist Editor (real-time, concurrent edits) | `playlists.py` · app: Playlists |
| Music Control Delegation (per-device licenses for friends) | `delegations.py` · app: Control |
| Action logs (platform, device, app version) | `middleware/action_log.py`, `POST /logs` |
| Security, ramp-up | [docs/SECURITY.md](docs/SECURITY.md), [docs/LOADTEST.md](docs/LOADTEST.md) |
| Bonuses: responsive web, iBeacon, free/premium, offline mode | [docs/BONUSES.md](docs/BONUSES.md) |

## Documentation

* [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) – components, data model, concurrency
* [docs/API.md](docs/API.md) – REST/JSON/WebSocket choices and protocol
* [docs/SECURITY.md](docs/SECURITY.md) – protections and identified hazards
* [docs/LOADTEST.md](docs/LOADTEST.md) – ramp-up measurements
* [docs/BONUSES.md](docs/BONUSES.md) – web, IoT, subscription, offline mode
* [docs/AI_USAGE.md](docs/AI_USAGE.md) – how AI tools were used
