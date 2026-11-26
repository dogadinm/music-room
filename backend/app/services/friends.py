import uuid

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Friendship, User
from app.schemas.users import Relation, UserSummary


def _pair(a: uuid.UUID, b: uuid.UUID):
    return or_(
        and_(Friendship.requester_id == a, Friendship.addressee_id == b),
        and_(Friendship.requester_id == b, Friendship.addressee_id == a),
    )


async def get_link(db: AsyncSession, a: uuid.UUID, b: uuid.UUID) -> Friendship | None:
    return (await db.execute(select(Friendship).where(_pair(a, b)))).scalar_one_or_none()


async def are_friends(db: AsyncSession, a: uuid.UUID, b: uuid.UUID) -> bool:
    link = await get_link(db, a, b)
    return link is not None and link.status == "accepted"


async def relation(db: AsyncSession, me: uuid.UUID, other: uuid.UUID) -> Relation:
    if me == other:
        return "self"
    link = await get_link(db, me, other)
    if link is None:
        return "none"
    if link.status == "accepted":
        return "friend"
    return "request_sent" if link.requester_id == me else "request_received"


async def friend_ids(db: AsyncSession, user_id: uuid.UUID) -> list[uuid.UUID]:
    rows = await db.execute(
        select(Friendship.requester_id, Friendship.addressee_id).where(
            Friendship.status == "accepted",
            or_(Friendship.requester_id == user_id, Friendship.addressee_id == user_id),
        )
    )
    return [b if a == user_id else a for a, b in rows.all()]


def summary(user: User) -> UserSummary:
    return UserSummary(
        id=user.id,
        display_name=user.display_name,
        avatar_url=(user.public_info or {}).get("avatar_url"),
    )
