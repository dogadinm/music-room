"""Music catalog backed by the public Deezer API.

Deezer only gives us track metadata and 30 s preview URLs. Everything else (queues, votes,
playlists, ordering, permissions, delegation) is implemented by Music Room itself.
"""

import json
import logging
from typing import Protocol

import httpx
from pydantic import BaseModel

from app.core.config import settings
from app.core.errors import AppError
from app.core.redis import get_redis

log = logging.getLogger("musicroom.catalog")

SEARCH_TTL = 600
TRACK_TTL = 86400


class Track(BaseModel):
    id: int
    title: str
    artist: str
    album: str | None = None
    cover_url: str | None = None
    preview_url: str | None = None
    duration: int = 0


class MusicCatalog(Protocol):
    async def search(self, query: str, limit: int = 25) -> list[Track]: ...

    async def get_track(self, track_id: int) -> Track: ...


def _parse(item: dict) -> Track:
    album = item.get("album") or {}
    return Track(
        id=item["id"],
        title=item.get("title") or "",
        artist=(item.get("artist") or {}).get("name") or "",
        album=album.get("title"),
        cover_url=album.get("cover_medium"),
        preview_url=item.get("preview") or None,
        duration=item.get("duration") or 0,
    )


class DeezerCatalog:
    async def _get(self, path: str, params: dict | None = None) -> dict:
        try:
            async with httpx.AsyncClient(base_url=settings.deezer_api_url, timeout=8) as http:
                response = await http.get(path, params=params)
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("deezer unavailable: %s", exc)
            raise AppError(502, "catalog_unavailable", "Music catalog unavailable") from exc
        if isinstance(data, dict) and "error" in data:
            if data["error"].get("code") == 800:  # "no data"
                raise AppError(404, "track_not_found", "Track not found")
            raise AppError(502, "catalog_unavailable", "Music catalog error")
        return data

    async def search(self, query: str, limit: int = 25) -> list[Track]:
        key = f"catalog:search:{limit}:{query.lower()}"
        redis = get_redis()
        if cached := await redis.get(key):
            return [Track(**t) for t in json.loads(cached)]
        data = await self._get("/search", {"q": query, "limit": limit})
        tracks = [_parse(item) for item in data.get("data", []) if item.get("type") == "track"]
        await redis.set(key, json.dumps([t.model_dump() for t in tracks]), ex=SEARCH_TTL)
        return tracks

    async def get_track(self, track_id: int) -> Track:
        key = f"catalog:track:{track_id}"
        redis = get_redis()
        if cached := await redis.get(key):
            return Track(**json.loads(cached))
        track = _parse(await self._get(f"/track/{track_id}"))
        await redis.set(key, track.model_dump_json(), ex=TRACK_TTL)
        return track


_catalog = DeezerCatalog()


def get_catalog() -> MusicCatalog:
    return _catalog
