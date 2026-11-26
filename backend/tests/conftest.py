"""Test setup: a dedicated Postgres database and Redis DB, schema rebuilt per session."""

import os
from pathlib import Path


def _load_root_env() -> dict[str, str]:
    env_file = Path(__file__).resolve().parents[2] / ".env"
    values: dict[str, str] = {}
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip()
    return values


_root = _load_root_env()
os.environ["ENV"] = "test"
os.environ["EMAIL_BACKEND"] = "memory"
os.environ["AUTH_RATE_LIMIT_PER_MINUTE"] = "10"
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or _root.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://musicroom:musicroom@localhost:5433/musicroom_test"
)
os.environ["REDIS_URL"] = os.environ.get("TEST_REDIS_URL") or _root.get(
    "TEST_REDIS_URL", "redis://localhost:6380/15"
)
os.environ.setdefault("GOOGLE_CLIENT_IDS", "test-google-client")
os.environ.setdefault("FACEBOOK_APP_ID", "test-fb-app")
os.environ.setdefault("FACEBOOK_APP_SECRET", "test-fb-secret")

import asyncpg  # noqa: E402
import pytest  # noqa: E402
from asgi_lifespan import LifespanManager  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from redis.asyncio import Redis  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.errors import AppError  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import *  # noqa: E402, F403
from app.models import User  # noqa: E402
from app.services import mailer  # noqa: E402
from app.services.catalog import Track, get_catalog  # noqa: E402
from app.services.social import SocialIdentity, get_social_verifier  # noqa: E402

DEVICE_HEADERS = {
    "X-Platform": "test",
    "X-Device-Model": "pytest",
    "X-App-Version": "0.0.0",
    "X-Device-Id": "test-device-1",
}


async def _ensure_database() -> None:
    url = make_url(settings.database_url)
    conn = await asyncpg.connect(
        user=url.username,
        password=url.password,
        host=url.host,
        port=url.port,
        database="postgres",
    )
    try:
        exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", url.database)
        if not exists:
            await conn.execute(f'CREATE DATABASE "{url.database}"')
    finally:
        await conn.close()


@pytest.fixture(scope="session", autouse=True)
async def _schema():
    await _ensure_database()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


@pytest.fixture(autouse=True)
async def _clean():
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    if tables:
        async with engine.begin() as conn:
            await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    redis = Redis.from_url(settings.redis_url)
    await redis.flushdb()
    await redis.aclose()
    mailer.outbox.clear()
    app.dependency_overrides[get_social_verifier] = lambda: FakeSocialVerifier()
    app.dependency_overrides[get_catalog] = lambda: FakeCatalog()
    yield
    app.dependency_overrides.clear()


class FakeSocialVerifier:
    """Tokens look like "<uid>|<email>|<name>" so tests can pick the identity."""

    async def verify(self, provider, token):
        if not token.startswith("valid:"):
            raise AppError(401, "invalid_social_token", "bad token")
        uid, email, name = token.removeprefix("valid:").split("|")
        return SocialIdentity(
            provider=provider, uid=uid, email=email or None, email_verified=True, name=name
        )


TRACKS = {
    i: Track(
        id=i,
        title=f"Song {i}",
        artist=f"Artist {i}",
        album="Album",
        cover_url=None,
        preview_url=f"https://cdn.example.com/{i}.mp3",
        duration=180,
    )
    for i in range(1, 51)
}


class FakeCatalog:
    async def search(self, query, limit=25):
        return [t for t in TRACKS.values() if query.lower() in t.title.lower()][:limit]

    async def get_track(self, track_id):
        if track_id not in TRACKS:
            raise AppError(404, "track_not_found", "Track not found")
        return TRACKS[track_id]


async def create_user(
    email: str = "alice@example.com",
    password: str = "Password1",
    name: str = "Alice",
    verified: bool = True,
) -> User:
    async with SessionLocal() as db:
        user = User(
            email=email,
            password_hash=hash_password(password),
            display_name=name,
            email_verified=verified,
        )
        db.add(user)
        await db.commit()
        return user


async def login(client, email: str = "alice@example.com", password: str = "Password1") -> dict:
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


async def auth_headers(client, email: str, name: str | None = None) -> dict:
    """Create a verified user and return Authorization headers for it."""
    await create_user(email=email, name=name or email.split("@")[0])
    tokens = await login(client, email)
    return {"Authorization": f"Bearer {tokens['access_token']}"}


@pytest.fixture
async def client():
    async with LifespanManager(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(
            transport=transport, base_url="http://test", headers=DEVICE_HEADERS
        ) as c:
            yield c


async def bulk_headers(prefix: str, count: int) -> list[dict]:
    """Many verified users with ready access tokens (bypasses /login and its rate limit)."""
    headers = []
    for i in range(count):
        user = await create_user(f"{prefix}{i}@example.com", name=f"{prefix} {i}")
        token, _ = create_access_token(user.id, 0, None)
        headers.append({"Authorization": f"Bearer {token}"})
    return headers
