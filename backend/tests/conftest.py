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
from sqlalchemy import text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import *  # noqa: E402, F403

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
    yield


@pytest.fixture
async def client():
    async with LifespanManager(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(
            transport=transport, base_url="http://test", headers=DEVICE_HEADERS
        ) as c:
            yield c
