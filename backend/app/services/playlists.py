import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, not_found
from app.db.session import set_lock_timeout
from app.models import Playlist, PlaylistItem, PlaylistMember, User
from app.realtime.hub import channel_authorizer
from app.schemas.playlists import ItemOut, PlaylistOut
from app.services.friends import summary


async def role_in(db: AsyncSession, playlist: Playlist, user_id: uuid.UUID) -> str | None:
    if playlist.owner_id == user_id:
        return "owner"
    return (
        await db.execute(
            select(PlaylistMember.role).where(
                PlaylistMember.playlist_id == playlist.id, PlaylistMember.user_id == user_id
            )
        )
    ).scalar_one_or_none()


def can_edit(playlist: Playlist, role: str | None) -> bool:
    return playlist.edit_license == "everyone" or role is not None


async def load_playlist(
    db: AsyncSession, playlist_id: uuid.UUID, user: User, *, lock: bool = False
) -> tuple[Playlist, str | None]:
    """A playlist the user may see; private ones are 404 for non-invited users.

    ``lock=True`` takes the playlist row lock: every edit of one playlist is serialised,
    so concurrent moves are applied one after the other against fresh neighbours.
    """
    if lock:
        await set_lock_timeout(db)
    playlist = await db.get(Playlist, playlist_id, with_for_update=lock, populate_existing=lock)
    if playlist is None:
        raise not_found("Playlist")
    role = await role_in(db, playlist, user.id)
    if playlist.visibility == "private" and role is None:
        raise not_found("Playlist")
    return playlist, role


async def load_for_edit(
    db: AsyncSession, playlist_id: uuid.UUID, user: User
) -> tuple[Playlist, str | None]:
    playlist, role = await load_playlist(db, playlist_id, user, lock=True)
    if not can_edit(playlist, role):
        raise AppError(403, "edit_not_allowed", "Only invited users can edit this playlist")
    return playlist, role


def item_out(item: PlaylistItem) -> ItemOut:
    return ItemOut(
        id=item.id,
        position=item.position,
        track_id=item.track_id,
        title=item.title,
        artist=item.artist,
        album=item.album,
        cover_url=item.cover_url,
        preview_url=item.preview_url,
        duration=item.duration,
        added_by=item.added_by,
    )


async def ordered_items(db: AsyncSession, playlist_id: uuid.UUID) -> list[PlaylistItem]:
    return list(
        (
            await db.execute(
                select(PlaylistItem)
                .where(PlaylistItem.playlist_id == playlist_id)
                .order_by(PlaylistItem.position)
            )
        ).scalars()
    )


async def playlist_out(db: AsyncSession, playlist: Playlist, role: str | None) -> PlaylistOut:
    owner = await db.get(User, playlist.owner_id)
    assert owner is not None
    return PlaylistOut(
        id=playlist.id,
        name=playlist.name,
        description=playlist.description,
        owner=summary(owner),
        visibility=playlist.visibility,  # type: ignore[arg-type]
        edit_license=playlist.edit_license,  # type: ignore[arg-type]
        version=playlist.version,
        my_role=role,  # type: ignore[arg-type]
        can_edit=can_edit(playlist, role),
        updated_at=playlist.updated_at,
        items=[item_out(i) for i in await ordered_items(db, playlist.id)],
    )


async def neighbour_after(
    db: AsyncSession, playlist_id: uuid.UUID, position: str | None, exclude: uuid.UUID | None
) -> str | None:
    """Position of the first item strictly after ``position`` (None = from the start)."""
    stmt = select(PlaylistItem.position).where(PlaylistItem.playlist_id == playlist_id)
    if position is not None:
        stmt = stmt.where(PlaylistItem.position > position)
    if exclude is not None:
        stmt = stmt.where(PlaylistItem.id != exclude)
    return (await db.execute(stmt.order_by(PlaylistItem.position).limit(1))).scalar_one_or_none()


async def last_position(db: AsyncSession, playlist_id: uuid.UUID) -> str | None:
    return (
        await db.execute(
            select(PlaylistItem.position)
            .where(PlaylistItem.playlist_id == playlist_id)
            .order_by(PlaylistItem.position.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


@channel_authorizer("playlist")
async def _can_watch_playlist(db: AsyncSession, user: User, resource_id: str) -> bool:
    playlist = await db.get(Playlist, uuid.UUID(resource_id))
    if playlist is None:
        return False
    return playlist.visibility == "public" or await role_in(db, playlist, user.id) is not None
