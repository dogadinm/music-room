"""Delta synchronisation for the offline mode (bonus).

The app keeps a local copy of what it needs offline (profile, friends, the playlists and
events the user belongs to). When back online it calls ``GET /sync?since=<server_time of the
previous sync>`` and gets:

* every playlist / event that changed (content or membership) since then, in full;
* the complete list of ids the user still has access to, so the app drops local copies of
  deleted or no-longer-shared items (no tombstones needed);
* the new ``server_time`` to use as the next cursor (server clock, never the phone's).

Local edits made offline are replayed through the normal endpoints with an
``Idempotency-Key``; conflicts come back as explicit 409s (``item_gone``...).
"""

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.me import _profile
from app.core.deps import get_current_user
from app.db.base import utcnow
from app.db.session import get_db
from app.models import Event, EventMember, Playlist, PlaylistMember, User
from app.schemas.events import EventOut
from app.schemas.playlists import PlaylistOut
from app.schemas.users import ProfileOut, UserSummary
from app.services import events as event_svc
from app.services import friends as friends_svc
from app.services import playlists as playlist_svc

router = APIRouter(prefix="/sync", tags=["sync"])


class SyncOut(BaseModel):
    server_time: datetime
    full: bool
    profile: ProfileOut
    friends: list[UserSummary]
    playlist_ids: list[str]
    playlists: list[PlaylistOut]
    event_ids: list[str]
    events: list[EventOut]


@router.get("", response_model=SyncOut, summary="Changes since the last sync (offline mode)")
async def sync(
    since: datetime | None = Query(
        default=None, description="server_time of the previous sync; omit for a full sync"
    ),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SyncOut:
    server_time = utcnow()

    playlist_rows = (
        await db.execute(
            select(Playlist, PlaylistMember.role, PlaylistMember.created_at)
            .join(PlaylistMember, PlaylistMember.playlist_id == Playlist.id)
            .where(PlaylistMember.user_id == user.id)
        )
    ).all()
    changed_playlists = [
        await playlist_svc.playlist_out(db, p, role)
        for p, role, joined in playlist_rows
        if since is None or p.updated_at > since or joined > since
    ]

    event_rows = (
        await db.execute(
            select(Event, EventMember.role, EventMember.created_at)
            .join(EventMember, EventMember.event_id == Event.id)
            .where(EventMember.user_id == user.id)
        )
    ).all()
    changed_events = [
        await event_svc.event_out(db, e, role)
        for e, role, joined in event_rows
        if since is None or e.updated_at > since or joined > since
    ]

    friend_ids = await friends_svc.friend_ids(db, user.id)
    friends = (
        [
            friends_svc.summary(u)
            for u in (await db.execute(select(User).where(or_(User.id.in_(friend_ids))))).scalars()
        ]
        if friend_ids
        else []
    )

    return SyncOut(
        server_time=server_time,
        full=since is None,
        profile=_profile(user),
        friends=friends,
        playlist_ids=[str(p.id) for p, _, _ in playlist_rows],
        playlists=changed_playlists,
        event_ids=[str(e.id) for e, _, _ in event_rows],
        events=changed_events,
    )
