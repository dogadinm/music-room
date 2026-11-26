import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import ValidationError
from sqlalchemy import and_, delete, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user
from app.core.errors import AppError, conflict, forbidden, not_found
from app.core.locks import resource_locks
from app.db.base import utcnow
from app.db.session import get_db
from app.models import Event, EventMember, EventTrack, User, Vote
from app.realtime.hub import publish
from app.schemas.events import (
    EventCreate,
    EventOut,
    EventSummary,
    EventUpdate,
    MemberIn,
    MemberOut,
    NextIn,
    Position,
    QueueOut,
    SuggestIn,
    VoteOut,
    check_geo_time,
)
from app.services import events as svc
from app.services import subscription
from app.services.catalog import MusicCatalog, get_catalog
from app.services.friends import summary

router = APIRouter(prefix="/events", tags=["events"])

QUEUED_ONLY = text("status = 'queued'")


def _owner_only(role: str | None) -> None:
    if role != "owner":
        raise forbidden("Only the event owner can do this")


def _ensure_can_vote(event: Event, role: str | None, position: Position) -> None:
    reason = svc.vote_denial(event, role, position, utcnow())
    if reason:
        raise AppError(403, "vote_not_allowed", reason)


@router.post("", status_code=201, response_model=EventOut, summary="Create an event")
async def create_event(
    body: EventCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EventOut:
    await subscription.ensure_quota(db, user, "events")
    event = Event(owner_id=user.id, **body.model_dump())
    db.add(event)
    await db.flush()
    db.add(EventMember(event_id=event.id, user_id=user.id, role="owner"))
    await db.commit()
    return await svc.event_out(db, event, "owner")


@router.get(
    "",
    response_model=list[EventSummary],
    summary="Events I can see",
    description="`all`: public events and events I belong to; `discover`: public events; "
    "`mine`: events I own; `invited`: private or public events I was invited to.",
)
async def list_events(
    scope: Literal["all", "discover", "mine", "invited"] = "all",
    q: str | None = Query(default=None, max_length=64),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[EventSummary]:
    membership = and_(EventMember.event_id == Event.id, EventMember.user_id == user.id)
    stmt = (
        select(Event, EventMember.role, User)
        .outerjoin(EventMember, membership)
        .join(User, User.id == Event.owner_id)
    )
    if scope == "discover":
        stmt = stmt.where(Event.visibility == "public")
    elif scope == "mine":
        stmt = stmt.where(Event.owner_id == user.id)
    elif scope == "invited":
        stmt = stmt.where(EventMember.role == "guest")
    else:
        stmt = stmt.where(or_(Event.visibility == "public", EventMember.user_id.is_not(None)))
    if q:
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(Event.name.ilike(f"%{escaped}%"))
    rows = await db.execute(stmt.order_by(Event.created_at.desc()).limit(100))
    return [
        EventSummary(
            id=event.id,
            name=event.name,
            owner=summary(owner),
            visibility=event.visibility,  # type: ignore[arg-type]
            vote_license=event.vote_license,  # type: ignore[arg-type]
            my_role=role,
        )
        for event, role, owner in rows.all()
    ]


@router.get("/{event_id}", response_model=EventOut, summary="Event details")
async def get_event(
    event_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EventOut:
    event, role = await svc.load_event(db, event_id, user)
    return await svc.event_out(db, event, role)


@router.patch("/{event_id}", response_model=EventOut, summary="Update an event (owner)")
async def update_event(
    event_id: uuid.UUID,
    body: EventUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EventOut:
    event, role = await svc.load_event(db, event_id, user, lock=True)
    _owner_only(role)
    for field, value in body.model_dump(exclude_unset=True).items():
        if value is not None or field in ("latitude", "longitude", "radius_m"):
            setattr(event, field, value)
    if event.vote_license == "geo_time":
        try:
            check_geo_time(EventUpdate.model_validate(event, from_attributes=True))
        except (ValueError, ValidationError) as exc:
            raise AppError(422, "invalid_license", str(exc)) from exc
    await db.commit()
    out = await svc.event_out(db, event, role)
    await publish(f"event:{event.id}", "event.updated", out.model_dump(mode="json"))
    return out


@router.delete("/{event_id}", status_code=204, summary="Delete an event (owner)")
async def delete_event(
    event_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    event, role = await svc.load_event(db, event_id, user, lock=True)
    _owner_only(role)
    event.current_track_id = None
    await db.flush()
    await db.delete(event)
    await db.commit()
    await publish(f"event:{event_id}", "event.deleted", {"id": str(event_id)})
    return Response(status_code=204)


# --- members / invitations -------------------------------------------------------------


@router.get("/{event_id}/members", response_model=list[MemberOut], summary="Invited users")
async def list_members(
    event_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[MemberOut]:
    await svc.load_event(db, event_id, user)
    rows = await db.execute(
        select(EventMember, User)
        .join(User, User.id == EventMember.user_id)
        .where(EventMember.event_id == event_id)
        .order_by(EventMember.created_at)
    )
    return [
        MemberOut(user=summary(u), role=m.role, created_at=m.created_at)  # type: ignore[arg-type]
        for m, u in rows.all()
    ]


@router.post(
    "/{event_id}/members",
    status_code=201,
    response_model=MemberOut,
    summary="Invite a user (owner). Invited users can find private events and vote.",
)
async def invite_member(
    event_id: uuid.UUID,
    body: MemberIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemberOut:
    event, role = await svc.load_event(db, event_id, user)
    _owner_only(role)
    invited = await db.get(User, body.user_id)
    if invited is None or not invited.is_active:
        raise not_found("User")
    result = await db.execute(
        insert(EventMember)
        .values(event_id=event.id, user_id=invited.id, role="guest", created_at=utcnow())
        .on_conflict_do_nothing()
        .returning(EventMember.created_at)
    )
    created_at = result.scalar_one_or_none()
    if created_at is None:
        raise conflict("already_member", "This user is already invited")
    await db.commit()
    await publish(
        f"user:{invited.id}",
        "event.invited",
        {
            "event_id": str(event.id),
            "name": event.name,
            "by": summary(user).model_dump(mode="json"),
        },
    )
    return MemberOut(user=summary(invited), role="guest", created_at=created_at)


@router.delete(
    "/{event_id}/members/{user_id}",
    status_code=204,
    summary="Remove a guest (owner) or leave the event (yourself)",
)
async def remove_member(
    event_id: uuid.UUID,
    user_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    event, role = await svc.load_event(db, event_id, user)
    if user_id == event.owner_id:
        raise AppError(400, "invalid_request", "The owner cannot leave the event")
    if role != "owner" and user_id != user.id:
        raise forbidden("Only the owner can remove other members")
    await db.execute(
        delete(EventMember).where(EventMember.event_id == event.id, EventMember.user_id == user_id)
    )
    await db.commit()
    return Response(status_code=204)


# --- queue & votes ---------------------------------------------------------------------


@router.get("/{event_id}/queue", response_model=QueueOut, summary="Now playing and the queue")
async def get_queue(
    event_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> QueueOut:
    await svc.load_event(db, event_id, user)
    return await svc.build_queue(db, event_id, user.id)


async def _add_vote(db: AsyncSession, track_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    """Insert the vote and bump the score atomically. False if the user had already voted."""
    inserted = (
        await db.execute(
            insert(Vote)
            .values(event_track_id=track_id, user_id=user_id, created_at=utcnow())
            .on_conflict_do_nothing()
            .returning(Vote.user_id)
        )
    ).scalar_one_or_none()
    if inserted is None:
        return False
    bumped = await db.execute(
        update(EventTrack)
        .where(EventTrack.id == track_id, EventTrack.status == "queued")
        .values(score=EventTrack.score + 1)
    )
    if bumped.rowcount == 0:  # played meanwhile
        await db.rollback()
        raise conflict("track_not_queued", "This track is not in the queue anymore")
    return True


@router.post(
    "/{event_id}/tracks",
    status_code=201,
    response_model=VoteOut,
    summary="Suggest a track. If it is already queued, this counts as a vote for it.",
)
async def suggest_track(
    event_id: uuid.UUID,
    body: SuggestIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    catalog: MusicCatalog = Depends(get_catalog),
) -> VoteOut:
    event, role = await svc.load_event(db, event_id, user)
    _ensure_can_vote(event, role, body)
    await db.commit()  # end the read transaction: no pooled connection held during HTTP call
    meta = await catalog.get_track(body.track_id)
    async with resource_locks.hold(f"event:{event_id}"):
        new_id = (
            await db.execute(
                insert(EventTrack)
                .values(
                    id=uuid.uuid4(),
                    event_id=event.id,
                    track_id=meta.id,
                    title=meta.title[:255],
                    artist=meta.artist[:255],
                    album=(meta.album or "")[:255] or None,
                    cover_url=meta.cover_url,
                    preview_url=meta.preview_url,
                    duration=meta.duration,
                    suggested_by=user.id,
                    score=0,
                    status="queued",
                    created_at=utcnow(),
                )
                .on_conflict_do_nothing(
                    index_elements=["event_id", "track_id"],
                    # Must be a literal: with a bind parameter Postgres cannot match the partial
                    # index once asyncpg switches the prepared statement to a generic plan.
                    index_where=QUEUED_ONLY,
                )
                .returning(EventTrack.id)
            )
        ).scalar_one_or_none()
        track_id = (
            new_id
            or (
                await db.execute(
                    select(EventTrack.id).where(
                        EventTrack.event_id == event.id,
                        EventTrack.track_id == meta.id,
                        EventTrack.status == "queued",
                    )
                )
            ).scalar_one()
        )
        changed = await _add_vote(db, track_id, user.id)
        await db.commit()
        track = await db.get(EventTrack, track_id, populate_existing=True)
        assert track is not None
        await svc.broadcast_queue(db, event.id)
        return VoteOut(
            track=svc.track_out(track, voted=True), changed=changed or new_id is not None
        )


async def _queued_track(db: AsyncSession, event: Event, track_id: uuid.UUID) -> EventTrack:
    track = await db.get(EventTrack, track_id)
    if track is None or track.event_id != event.id:
        raise not_found("Track")
    return track


@router.post(
    "/{event_id}/tracks/{track_id}/vote",
    response_model=VoteOut,
    summary="Vote for a queued track (idempotent)",
)
async def vote(
    event_id: uuid.UUID,
    track_id: uuid.UUID,
    body: Position,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> VoteOut:
    async with resource_locks.hold(f"event:{event_id}"):
        event, role = await svc.load_event(db, event_id, user)
        _ensure_can_vote(event, role, body)
        track = await _queued_track(db, event, track_id)
        if track.status != "queued":
            raise conflict("track_not_queued", "This track is not in the queue anymore")
        changed = await _add_vote(db, track.id, user.id)
        await db.commit()
        await db.refresh(track)
        if changed:
            await svc.broadcast_queue(db, event.id)
        return VoteOut(track=svc.track_out(track, voted=True), changed=changed)


@router.delete(
    "/{event_id}/tracks/{track_id}/vote",
    response_model=VoteOut,
    summary="Withdraw my vote (idempotent)",
)
async def unvote(
    event_id: uuid.UUID,
    track_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> VoteOut:
    async with resource_locks.hold(f"event:{event_id}"):
        event, _ = await svc.load_event(db, event_id, user)
        track = await _queued_track(db, event, track_id)
        removed = (
            await db.execute(
                delete(Vote)
                .where(Vote.event_track_id == track.id, Vote.user_id == user.id)
                .returning(Vote.user_id)
            )
        ).scalar_one_or_none()
        if removed is not None:
            await db.execute(
                update(EventTrack)
                .where(EventTrack.id == track.id)
                .values(score=EventTrack.score - 1)
            )
        await db.commit()
        await db.refresh(track)
        if removed is not None:
            await svc.broadcast_queue(db, event.id)
        return VoteOut(track=svc.track_out(track, voted=False), changed=removed is not None)


@router.delete(
    "/{event_id}/tracks/{track_id}",
    status_code=204,
    summary="Remove a queued track (owner, or the user who suggested it)",
)
async def remove_track(
    event_id: uuid.UUID,
    track_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    event, role = await svc.load_event(db, event_id, user)
    track = await _queued_track(db, event, track_id)
    if role != "owner" and track.suggested_by != user.id:
        raise forbidden("Only the owner or the suggester can remove this track")
    if track.status != "queued":
        raise conflict("track_not_queued", "Only queued tracks can be removed")
    await db.delete(track)
    await db.commit()
    await svc.broadcast_queue(db, event.id)
    return Response(status_code=204)


@router.post(
    "/{event_id}/next",
    response_model=QueueOut,
    summary="Finish the current track and start the most voted one (owner's player)",
    responses={409: {"description": "expected_current_id is stale: someone already skipped"}},
)
async def next_track(
    event_id: uuid.UUID,
    body: NextIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> QueueOut:
    async with resource_locks.hold(f"event:{event_id}"):
        # Lock the event row: concurrent "next" calls are serialised and the stale one fails.
        event, role = await svc.load_event(db, event_id, user, lock=True)
        _owner_only(role)
        if event.current_track_id != body.expected_current_id:
            raise conflict("stale_current_track", "The current track has already changed")
        if event.current_track_id is not None:
            await db.execute(
                update(EventTrack)
                .where(EventTrack.id == event.current_track_id)
                .values(status="played", played_at=utcnow())
            )
        top = (
            await db.execute(
                select(EventTrack)
                .where(EventTrack.event_id == event.id, EventTrack.status == "queued")
                .order_by(EventTrack.score.desc(), EventTrack.created_at.asc(), EventTrack.id.asc())
                .limit(1)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if top is not None:
            top.status = "playing"
        event.current_track_id = top.id if top else None
        await db.commit()
        await svc.broadcast_queue(db, event.id)
        return await svc.build_queue(db, event.id, user.id)
