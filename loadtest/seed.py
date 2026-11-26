"""Seed a database for load testing.

Creates N verified users who are all friends with a "player" owner, a public event, a public
playlist and a device every user may control, then writes loadtest/results/seed.json.

    cd backend && uv run python ../loadtest/seed.py --users 1000
"""

import argparse
import asyncio
import json
import sys
import uuid
from pathlib import Path

import httpx
from sqlalchemy import delete, insert, or_

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.config import settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models import (  # noqa: E402
    Delegation,
    Device,
    Event,
    EventMember,
    Friendship,
    Playlist,
    PlaylistItem,
    PlaylistMember,
    User,
)
from app.services.ordering import key_between  # noqa: E402

PASSWORD = "LoadTest123"
OUT = Path(__file__).resolve().parent / "results" / "seed.json"
QUERIES = ["daft punk", "the weeknd", "beyonce", "coldplay", "stromae"]


def catalog_tracks() -> list[dict]:
    tracks: dict[int, dict] = {}
    for q in QUERIES:
        data = httpx.get(f"{settings.deezer_api_url}/search", params={"q": q, "limit": 10}).json()
        for item in data.get("data", []):
            tracks[item["id"]] = {
                "track_id": item["id"],
                "title": item["title"][:255],
                "artist": item["artist"]["name"][:255],
                "preview_url": item.get("preview"),
                "duration": item.get("duration", 0),
            }
    return list(tracks.values())


async def main(count: int) -> None:
    tracks = catalog_tracks()
    password_hash = hash_password(PASSWORD)
    owner_id = uuid.uuid4()
    users = [
        {
            "id": uuid.uuid4(),
            "email": f"loadtest{i}@example.com",
            "display_name": f"Load {i}",
            "password_hash": password_hash,
            "email_verified": True,
        }
        for i in range(count)
    ]
    async with SessionLocal() as db:
        await db.execute(
            delete(User).where(
                or_(User.email.like("loadtest%@example.com"), User.email == "loadowner@example.com")
            )
        )
        await db.execute(
            insert(User),
            [
                {
                    "id": owner_id,
                    "email": "loadowner@example.com",
                    "display_name": "Load owner",
                    "password_hash": password_hash,
                    "email_verified": True,
                },
                *users,
            ],
        )
        await db.execute(
            insert(Friendship),
            [
                {"id": uuid.uuid4(), "requester_id": owner_id, "addressee_id": u["id"],
                 "status": "accepted"}
                for u in users
            ],
        )
        device_id = uuid.uuid4()
        db.add(
            Device(
                id=device_id,
                user_id=owner_id,
                client_id="loadtest-player",
                name="Party speaker",
                platform="android",
                model="loadtest",
                app_version="1.0.0",
            )
        )
        await db.flush()
        await db.execute(
            insert(Delegation),
            [
                {"id": uuid.uuid4(), "device_id": device_id, "owner_id": owner_id,
                 "delegate_id": u["id"], "can_play_pause": True, "can_skip": True,
                 "can_volume": True}
                for u in users
            ],
        )
        event = Event(owner_id=owner_id, name="Load test party")
        playlist = Playlist(owner_id=owner_id, name="Load test radio")
        db.add_all([event, playlist])
        await db.flush()
        db.add(EventMember(event_id=event.id, user_id=owner_id, role="owner"))
        db.add(PlaylistMember(playlist_id=playlist.id, user_id=owner_id, role="owner"))
        position = None
        for track in tracks:
            position = key_between(position, None)
            db.add(
                PlaylistItem(
                    playlist_id=playlist.id,
                    position=position,
                    track_id=track["track_id"],
                    title=track["title"],
                    artist=track["artist"],
                    preview_url=track["preview_url"],
                    duration=track["duration"],
                )
            )
        await db.commit()

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(
        json.dumps(
            {
                "users": count,
                "password": PASSWORD,
                "event_id": str(event.id),
                "playlist_id": str(playlist.id),
                "device_id": str(device_id),
                "track_ids": [t["track_id"] for t in tracks],
            },
            indent=2,
        )
    )
    print(f"seeded {count} users, {len(tracks)} tracks -> {OUT}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--users", type=int, default=1000)
    asyncio.run(main(parser.parse_args().users))
