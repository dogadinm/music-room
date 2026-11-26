import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user
from app.core.errors import not_found
from app.db.session import get_db
from app.models import User
from app.schemas.users import (
    FriendsInfo,
    MusicPreferences,
    PrivateInfo,
    PublicInfo,
    UserProfileOut,
    UserSummary,
)
from app.services import friends as friends_service

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserSummary], summary="Search users by display name")
async def search_users(
    q: str = Query(min_length=2, max_length=64),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[UserSummary]:
    pattern = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    rows = await db.execute(
        select(User)
        .where(User.display_name.ilike(pattern), User.id != user.id, User.is_active)
        .order_by(User.display_name)
        .limit(20)
    )
    return [friends_service.summary(u) for u in rows.scalars()]


@router.get(
    "/{user_id}",
    response_model=UserProfileOut,
    summary="A user's profile: friends-only info for friends, private info only for yourself",
)
async def get_user(
    user_id: uuid.UUID,
    me: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserProfileOut:
    other = await db.get(User, user_id)
    if other is None or not other.is_active:
        raise not_found("User")
    relation = await friends_service.relation(db, me.id, other.id)
    return UserProfileOut(
        id=other.id,
        display_name=other.display_name,
        relation=relation,
        public_info=PublicInfo(**(other.public_info or {})),
        music_preferences=MusicPreferences(**(other.music_preferences or {})),
        friends_info=(
            FriendsInfo(**(other.friends_info or {})) if relation in ("self", "friend") else None
        ),
        private_info=PrivateInfo(**(other.private_info or {})) if relation == "self" else None,
    )
