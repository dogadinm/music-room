"""Free (limited) and premium (unlimited) plans.

Payment is simulated: switching plan is a single call. A real store integration (Google Play
Billing / App Store) would verify a purchase receipt server-side before calling ``set_plan``.
"""

import uuid
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import AppError
from app.models import Delegation, Event, Playlist, User

Quota = Literal["playlists", "events", "delegates_per_device"]


def limits(plan: str) -> dict[str, int | None]:
    if plan == "premium" or not settings.subscriptions_enforced:
        return {"playlists": None, "events": None, "delegates_per_device": None}
    return {
        "playlists": settings.free_max_playlists,
        "events": settings.free_max_events,
        "delegates_per_device": settings.free_max_delegates_per_device,
    }


async def usage(db: AsyncSession, user_id: uuid.UUID) -> dict[str, int]:
    playlists = await db.scalar(
        select(func.count()).select_from(Playlist).where(Playlist.owner_id == user_id)
    )
    events = await db.scalar(
        select(func.count()).select_from(Event).where(Event.owner_id == user_id)
    )
    return {"playlists": playlists or 0, "events": events or 0}


async def ensure_quota(
    db: AsyncSession, user: User, quota: Quota, device_id: uuid.UUID | None = None
) -> None:
    """Raise 403 premium_required when a free user reached a limit.

    The user row is locked so two parallel creations cannot both pass the check.
    """
    limit = limits(user.plan)[quota]
    if limit is None:
        return
    await db.execute(select(User.id).where(User.id == user.id).with_for_update())
    if quota == "playlists":
        count = (await usage(db, user.id))["playlists"]
    elif quota == "events":
        count = (await usage(db, user.id))["events"]
    else:
        count = await db.scalar(
            select(func.count()).select_from(Delegation).where(Delegation.device_id == device_id)
        )
    if (count or 0) >= limit:
        label = quota.replace("_", " ")
        raise AppError(
            403,
            "premium_required",
            f"The free plan allows {limit} {label}. Upgrade to premium for unlimited use.",
        )
