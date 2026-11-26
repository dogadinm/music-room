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

Requirements: Docker, [uv](https://docs.astral.sh/uv/), GNU make, Flutter (for the app).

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

Secrets live only in `.env` (git-ignored). `.env.example` lists every variable.

## Documentation

* [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) – components, data model, concurrency
* [docs/API.md](docs/API.md) – REST/JSON/WebSocket choices and protocol
* [docs/SECURITY.md](docs/SECURITY.md) – protections and identified hazards
* [docs/LOADTEST.md](docs/LOADTEST.md) – ramp-up measurements
* [docs/AI_USAGE.md](docs/AI_USAGE.md) – how AI tools were used
