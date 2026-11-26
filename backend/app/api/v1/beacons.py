"""IoT bonus: iBeacons placed at events, and geofencing as a fallback.

The organiser attaches a beacon to the event (``POST /events/{id}/beacon``) and configures a
physical beacon (or a phone in beacon mode) with the returned UUID / major / minor. Phones
ranging that UUID call ``/beacons/resolve`` and show the event: what it is, how to get there,
which music, and a button to join and vote.
"""

import math
import secrets
import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import and_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deps import get_current_user
from app.core.errors import AppError, forbidden, not_found
from app.db.session import get_db
from app.models import Event, User
from app.schemas.events import BeaconOut, EventOut, NearbyEventOut
from app.services import events as svc

router = APIRouter(tags=["iot"])

MAX_ASSIGN_ATTEMPTS = 10


@router.post(
    "/events/{event_id}/beacon",
    response_model=BeaconOut,
    summary="Attach an iBeacon identity to the event (owner)",
)
async def attach_beacon(
    event_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> BeaconOut:
    event, role = await svc.load_event(db, event_id, user, lock=True)
    if role != "owner":
        raise forbidden("Only the event owner can do this")
    if event.beacon_major is None:
        for _ in range(MAX_ASSIGN_ATTEMPTS):
            event.beacon_major = secrets.randbelow(65535) + 1
            event.beacon_minor = secrets.randbelow(65535) + 1
            try:
                await db.commit()
                break
            except IntegrityError:
                await db.rollback()
                event, _ = await svc.load_event(db, event_id, user, lock=True)
        else:
            raise AppError(503, "busy", "Could not allocate a beacon id, retry")
    assert event.beacon_major is not None and event.beacon_minor is not None
    return BeaconOut(uuid=settings.beacon_uuid, major=event.beacon_major, minor=event.beacon_minor)


@router.delete("/events/{event_id}/beacon", status_code=204, summary="Detach the beacon (owner)")
async def detach_beacon(
    event_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    event, role = await svc.load_event(db, event_id, user, lock=True)
    if role != "owner":
        raise forbidden("Only the event owner can do this")
    event.beacon_major = event.beacon_minor = None
    await db.commit()
    return Response(status_code=204)


@router.get(
    "/beacons/resolve",
    response_model=EventOut,
    summary="Which event is this beacon announcing? (public events, or ones you are invited to)",
)
async def resolve_beacon(
    uuid_: str = Query(alias="uuid", max_length=36),
    major: int = Query(ge=1, le=65535),
    minor: int = Query(ge=1, le=65535),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EventOut:
    if uuid_.lower() != settings.beacon_uuid.lower():
        raise not_found("Beacon")
    event_id = await db.scalar(
        select(Event.id).where(Event.beacon_major == major, Event.beacon_minor == minor)
    )
    if event_id is None:
        raise not_found("Beacon")
    event, role = await svc.load_event(db, event_id, user)
    return await svc.event_out(db, event, role)


@router.get(
    "/nearby/events",
    response_model=list[NearbyEventOut],
    summary="Public events around a position (geofencing fallback when BLE is unavailable)",
)
async def nearby_events(
    latitude: float = Query(ge=-90, le=90),
    longitude: float = Query(ge=-180, le=180),
    radius_m: int = Query(default=2000, ge=50, le=50_000),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[NearbyEventOut]:
    # Cheap bounding box in SQL, exact distance in Python.
    dlat = radius_m / 111_320
    dlon = radius_m / (111_320 * max(math.cos(math.radians(latitude)), 0.01))
    rows = await db.execute(
        select(Event).where(
            Event.visibility == "public",
            Event.latitude.is_not(None),
            and_(Event.latitude >= latitude - dlat, Event.latitude <= latitude + dlat),
            and_(Event.longitude >= longitude - dlon, Event.longitude <= longitude + dlon),
        )
    )
    found: list[NearbyEventOut] = []
    for event in rows.scalars():
        assert event.latitude is not None and event.longitude is not None
        distance = svc.distance_m(latitude, longitude, event.latitude, event.longitude)
        if distance <= radius_m:
            out = await svc.event_out(db, event, await svc.role_in(db, event, user.id))
            found.append(NearbyEventOut(**out.model_dump(), distance_m=int(distance)))
    return sorted(found, key=lambda e: e.distance_m or 0)[:50]
