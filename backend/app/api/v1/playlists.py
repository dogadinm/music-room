import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import and_, delete, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user
from app.core.errors import AppError, conflict, forbidden, not_found
from app.core.locks import resource_locks
from app.db.base import utcnow
from app.db.session import get_db
from app.models import Playlist, PlaylistItem, PlaylistMember, User
from app.realtime.hub import publish
from app.schemas.events import MemberIn, MemberOut
from app.schemas.playlists import (
    AddItemIn,
    MoveItemIn,
    OpOut,
    PlaylistCreate,
    PlaylistOut,
    PlaylistSummary,
    PlaylistUpdate,
)
from app.services import playlists as svc
from app.services import subscription
from app.services.catalog import MusicCatalog, get_catalog
from app.services.friends import summary
from app.services.ordering import key_between

router = APIRouter(prefix="/playlists", tags=["playlists"])


def _owner_only(role: str | None) -> None:
    if role != "owner":
        raise forbidden("Only the playlist owner can do this")


async def _commit_op(db: AsyncSession, playlist: Playlist, op: OpOut) -> OpOut:
    playlist.version += 1
    playlist.updated_at = utcnow()
    op.version = playlist.version
    await db.commit()
    await publish(f"playlist:{playlist.id}", "playlist.op", op.model_dump(mode="json"))
    return op


@router.post("", status_code=201, response_model=PlaylistOut, summary="Create a playlist")
async def create_playlist(
    body: PlaylistCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PlaylistOut:
    await subscription.ensure_quota(db, user, "playlists")
    playlist = Playlist(owner_id=user.id, **body.model_dump())
    db.add(playlist)
    await db.flush()
    db.add(PlaylistMember(playlist_id=playlist.id, user_id=user.id, role="owner"))
    await db.commit()
    return await svc.playlist_out(db, playlist, "owner")


@router.get(
    "",
    response_model=list[PlaylistSummary],
    summary="Playlists I can see",
    description="`all`: public ones and the ones I belong to; `discover`: public; "
    "`mine`: owned; `shared`: the ones I was invited to.",
)
async def list_playlists(
    scope: Literal["all", "discover", "mine", "shared"] = "all",
    q: str | None = Query(default=None, max_length=64),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[PlaylistSummary]:
    membership = and_(PlaylistMember.playlist_id == Playlist.id, PlaylistMember.user_id == user.id)
    stmt = (
        select(Playlist, PlaylistMember.role, User)
        .outerjoin(PlaylistMember, membership)
        .join(User, User.id == Playlist.owner_id)
    )
    if scope == "discover":
        stmt = stmt.where(Playlist.visibility == "public")
    elif scope == "mine":
        stmt = stmt.where(Playlist.owner_id == user.id)
    elif scope == "shared":
        stmt = stmt.where(PlaylistMember.role == "editor")
    else:
        stmt = stmt.where(or_(Playlist.visibility == "public", PlaylistMember.user_id.is_not(None)))
    if q:
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(Playlist.name.ilike(f"%{escaped}%"))
    rows = await db.execute(stmt.order_by(Playlist.updated_at.desc()).limit(100))
    return [
        PlaylistSummary(
            id=p.id,
            name=p.name,
            owner=summary(owner),
            visibility=p.visibility,  # type: ignore[arg-type]
            edit_license=p.edit_license,  # type: ignore[arg-type]
            version=p.version,
            my_role=role,
            updated_at=p.updated_at,
        )
        for p, role, owner in rows.all()
    ]


@router.get("/{playlist_id}", response_model=PlaylistOut, summary="A playlist and its tracks")
async def get_playlist(
    playlist_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PlaylistOut:
    playlist, role = await svc.load_playlist(db, playlist_id, user)
    return await svc.playlist_out(db, playlist, role)


@router.patch("/{playlist_id}", response_model=PlaylistOut, summary="Update settings (owner)")
async def update_playlist(
    playlist_id: uuid.UUID,
    body: PlaylistUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PlaylistOut:
    playlist, role = await svc.load_playlist(db, playlist_id, user, lock=True)
    _owner_only(role)
    for field, value in body.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(playlist, field, value)
    playlist.version += 1
    playlist.updated_at = utcnow()
    await db.commit()
    out = await svc.playlist_out(db, playlist, role)
    await publish(
        f"playlist:{playlist.id}",
        "playlist.updated",
        out.model_dump(mode="json", exclude={"items", "my_role", "can_edit"}),
    )
    return out


@router.delete("/{playlist_id}", status_code=204, summary="Delete a playlist (owner)")
async def delete_playlist(
    playlist_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    playlist, role = await svc.load_playlist(db, playlist_id, user, lock=True)
    _owner_only(role)
    await db.delete(playlist)
    await db.commit()
    await publish(f"playlist:{playlist_id}", "playlist.deleted", {"id": str(playlist_id)})
    return Response(status_code=204)


# --- members ---------------------------------------------------------------------------


@router.get("/{playlist_id}/members", response_model=list[MemberOut])
async def list_members(
    playlist_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[MemberOut]:
    await svc.load_playlist(db, playlist_id, user)
    rows = await db.execute(
        select(PlaylistMember, User)
        .join(User, User.id == PlaylistMember.user_id)
        .where(PlaylistMember.playlist_id == playlist_id)
        .order_by(PlaylistMember.created_at)
    )
    return [
        MemberOut(user=summary(u), role=m.role, created_at=m.created_at)  # type: ignore[arg-type]
        for m, u in rows.all()
    ]


@router.post(
    "/{playlist_id}/members",
    status_code=201,
    response_model=MemberOut,
    summary="Invite a user (owner): they can see a private playlist and edit it",
)
async def invite_member(
    playlist_id: uuid.UUID,
    body: MemberIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemberOut:
    playlist, role = await svc.load_playlist(db, playlist_id, user)
    _owner_only(role)
    invited = await db.get(User, body.user_id)
    if invited is None or not invited.is_active:
        raise not_found("User")
    created_at = (
        await db.execute(
            insert(PlaylistMember)
            .values(playlist_id=playlist.id, user_id=invited.id, role="editor", created_at=utcnow())
            .on_conflict_do_nothing()
            .returning(PlaylistMember.created_at)
        )
    ).scalar_one_or_none()
    if created_at is None:
        raise conflict("already_member", "This user is already invited")
    await db.commit()
    await publish(
        f"user:{invited.id}",
        "playlist.invited",
        {
            "playlist_id": str(playlist.id),
            "name": playlist.name,
            "by": summary(user).model_dump(mode="json"),
        },
    )
    return MemberOut(user=summary(invited), role="editor", created_at=created_at)


@router.delete("/{playlist_id}/members/{user_id}", status_code=204)
async def remove_member(
    playlist_id: uuid.UUID,
    user_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    playlist, role = await svc.load_playlist(db, playlist_id, user)
    if user_id == playlist.owner_id:
        raise AppError(400, "invalid_request", "The owner cannot leave the playlist")
    if role != "owner" and user_id != user.id:
        raise forbidden("Only the owner can remove other members")
    await db.execute(
        delete(PlaylistMember).where(
            PlaylistMember.playlist_id == playlist.id, PlaylistMember.user_id == user_id
        )
    )
    await db.commit()
    return Response(status_code=204)


# --- real-time editing -----------------------------------------------------------------


async def _item(db: AsyncSession, playlist: Playlist, item_id: uuid.UUID, code: str):
    item = await db.get(PlaylistItem, item_id)
    if item is None or item.playlist_id != playlist.id:
        raise conflict(code, "This track was removed from the playlist meanwhile")
    return item


@router.post(
    "/{playlist_id}/items",
    status_code=201,
    response_model=OpOut,
    summary="Add a track (end by default, or after an item, or at the start)",
    responses={409: {"description": "after_item_id was removed meanwhile (anchor_gone)"}},
)
async def add_item(
    playlist_id: uuid.UUID,
    body: AddItemIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    catalog: MusicCatalog = Depends(get_catalog),
) -> OpOut:
    await db.commit()  # release the connection taken by authentication during the HTTP call
    meta = await catalog.get_track(body.track_id)  # outside the lock: network call
    async with resource_locks.hold(f"playlist:{playlist_id}"):
        playlist, _ = await svc.load_for_edit(db, playlist_id, user)
        if body.at_start:
            position = key_between(None, await svc.neighbour_after(db, playlist.id, None, None))
        elif body.after_item_id is not None:
            anchor = await _item(db, playlist, body.after_item_id, "anchor_gone")
            following = await svc.neighbour_after(db, playlist.id, anchor.position, None)
            position = key_between(anchor.position, following)
        else:
            position = key_between(await svc.last_position(db, playlist.id), None)
        item = PlaylistItem(
            playlist_id=playlist.id,
            position=position,
            track_id=meta.id,
            title=meta.title[:255],
            artist=meta.artist[:255],
            album=(meta.album or "")[:255] or None,
            cover_url=meta.cover_url,
            preview_url=meta.preview_url,
            duration=meta.duration,
            added_by=user.id,
        )
        db.add(item)
        await db.flush()
        op = OpOut(version=0, kind="add", item_id=item.id, item=svc.item_out(item))
        return await _commit_op(db, playlist, op)


@router.post(
    "/{playlist_id}/items/{item_id}/move",
    response_model=OpOut,
    summary="Move a track right after another one (or to the start)",
    responses={
        409: {"description": "The item (item_gone) or the anchor (anchor_gone) was removed"}
    },
)
async def move_item(
    playlist_id: uuid.UUID,
    item_id: uuid.UUID,
    body: MoveItemIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OpOut:
    async with resource_locks.hold(f"playlist:{playlist_id}"):
        playlist, _ = await svc.load_for_edit(db, playlist_id, user)
        item = await _item(db, playlist, item_id, "item_gone")
        if body.after_item_id == item.id:
            raise AppError(400, "invalid_move", "An item cannot be moved after itself")
        if body.after_item_id is None:
            before = None
        else:
            before = (await _item(db, playlist, body.after_item_id, "anchor_gone")).position
        after = await svc.neighbour_after(db, playlist.id, before, exclude=item.id)
        item.position = key_between(before, after)
        await db.flush()
        op = OpOut(version=0, kind="move", item_id=item.id, item=svc.item_out(item))
        return await _commit_op(db, playlist, op)


@router.delete(
    "/{playlist_id}/items/{item_id}",
    response_model=OpOut,
    summary="Remove a track",
)
async def remove_item(
    playlist_id: uuid.UUID,
    item_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OpOut:
    async with resource_locks.hold(f"playlist:{playlist_id}"):
        playlist, _ = await svc.load_for_edit(db, playlist_id, user)
        item = await _item(db, playlist, item_id, "item_gone")
        await db.delete(item)
        await db.flush()
        return await _commit_op(db, playlist, OpOut(version=0, kind="remove", item_id=item_id))
