from fastapi import APIRouter, Depends, Query

from app.core.deps import get_current_user
from app.models import User
from app.services.catalog import MusicCatalog, Track, get_catalog

router = APIRouter(prefix="/music", tags=["music"])


@router.get("/search", response_model=list[Track], summary="Search tracks in the catalog")
async def search(
    q: str = Query(min_length=1, max_length=100),
    limit: int = Query(default=25, ge=1, le=50),
    _: User = Depends(get_current_user),
    catalog: MusicCatalog = Depends(get_catalog),
) -> list[Track]:
    return await catalog.search(q.strip(), limit)


@router.get("/tracks/{track_id}", response_model=Track, summary="One catalog track")
async def track(
    track_id: int,
    _: User = Depends(get_current_user),
    catalog: MusicCatalog = Depends(get_catalog),
) -> Track:
    return await catalog.get_track(track_id)
