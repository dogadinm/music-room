import math
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import not_found
from app.db.session import set_lock_timeout
from app.models import Event, EventMember, EventTrack, User, Vote
from app.realtime.hub import channel_authorizer, publish
from app.schemas.events import EventOut, EventTrackOut, Position, QueueOut
from app.services.friends import summary

EARTH_RADIUS_M = 6_371_000


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance (haversine)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


async def role_in(db: AsyncSession, event: Event, user_id: uuid.UUID) -> str | None:
    if event.owner_id == user_id:
        return "owner"
    return (
        await db.execute(
            select(EventMember.role).where(
                EventMember.event_id == event.id, EventMember.user_id == user_id
            )
        )
    ).scalar_one_or_none()


async def load_event(
    db: AsyncSession, event_id: uuid.UUID, user: User, *, lock: bool = False
) -> tuple[Event, str | None]:
    """Fetch an event the user may see. Private events are 404 for non-invited users."""
    if lock:
        await set_lock_timeout(db)
    event = await db.get(Event, event_id, with_for_update=lock)
    if event is None:
        raise not_found("Event")
    role = await role_in(db, event, user.id)
    if event.visibility == "private" and role is None:
        raise not_found("Event")
    return event, role


def vote_denial(event: Event, role: str | None, position: Position, now: datetime) -> str | None:
    """Why the user may not vote (None = allowed). Implements the license rules."""
    if event.vote_license == "everyone" or role == "owner":
        return None
    if event.vote_license == "invited":
        return None if role else "Only invited users can vote in this event"
    # geo_time: be at the right place at the right time
    if event.vote_starts_at and now < event.vote_starts_at:
        return "Voting has not started yet"
    if event.vote_ends_at and now > event.vote_ends_at:
        return "Voting is over"
    if position.latitude is None or position.longitude is None:
        return "Your location is required to vote in this event"
    assert event.latitude is not None and event.longitude is not None
    distance = distance_m(position.latitude, position.longitude, event.latitude, event.longitude)
    if distance > (event.radius_m or 0):
        return "You must be at the event location to vote"
    return None


async def event_out(db: AsyncSession, event: Event, role: str | None) -> EventOut:
    owner = await db.get(User, event.owner_id)
    assert owner is not None
    return EventOut(
        id=event.id,
        name=event.name,
        description=event.description,
        address=event.address,
        genres=list(event.genres or []),
        owner=summary(owner),
        visibility=event.visibility,  # type: ignore[arg-type]
        vote_license=event.vote_license,  # type: ignore[arg-type]
        latitude=event.latitude,
        longitude=event.longitude,
        radius_m=event.radius_m,
        vote_starts_at=event.vote_starts_at,
        vote_ends_at=event.vote_ends_at,
        my_role=role,  # type: ignore[arg-type]
        created_at=event.created_at,
    )


def track_out(track: EventTrack, voted: bool = False) -> EventTrackOut:
    return EventTrackOut(
        id=track.id,
        track_id=track.track_id,
        title=track.title,
        artist=track.artist,
        album=track.album,
        cover_url=track.cover_url,
        preview_url=track.preview_url,
        duration=track.duration,
        score=track.score,
        status=track.status,  # type: ignore[arg-type]
        suggested_by=track.suggested_by,
        voted_by_me=voted,
        created_at=track.created_at,
    )


async def build_queue(db: AsyncSession, event_id: uuid.UUID, user_id: uuid.UUID | None) -> QueueOut:
    rows = (
        (
            await db.execute(
                select(EventTrack)
                .where(EventTrack.event_id == event_id, EventTrack.status != "played")
                .order_by(EventTrack.score.desc(), EventTrack.created_at.asc(), EventTrack.id.asc())
            )
        )
        .scalars()
        .all()
    )
    voted: set[uuid.UUID] = set()
    if user_id is not None and rows:
        voted = set(
            (
                await db.execute(
                    select(Vote.event_track_id).where(
                        Vote.user_id == user_id,
                        Vote.event_track_id.in_([t.id for t in rows]),
                    )
                )
            ).scalars()
        )
    playing = next((t for t in rows if t.status == "playing"), None)
    return QueueOut(
        event_id=event_id,
        now_playing=track_out(playing, playing.id in voted) if playing else None,
        tracks=[track_out(t, t.id in voted) for t in rows if t.status == "queued"],
    )


async def broadcast_queue(db: AsyncSession, event_id: uuid.UUID) -> None:
    """Push the new queue (without per-user fields) to everyone watching the event."""
    queue = await build_queue(db, event_id, None)
    await publish(f"event:{event_id}", "event.queue", queue.model_dump(mode="json"))


@channel_authorizer("event")
async def _can_watch_event(db: AsyncSession, user: User, resource_id: str) -> bool:
    event = await db.get(Event, uuid.UUID(resource_id))
    if event is None:
        return False
    return event.visibility == "public" or await role_in(db, event, user.id) is not None
