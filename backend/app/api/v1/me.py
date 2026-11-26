from typing import Literal

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user
from app.core.errors import AppError
from app.db.base import utcnow
from app.db.session import get_db
from app.models import SocialAccount, User
from app.schemas.auth import MeOut, SocialIn, SubscriptionIn, SubscriptionLimits, SubscriptionOut
from app.schemas.users import (
    FriendsInfo,
    MusicPreferences,
    PrivateInfo,
    ProfileOut,
    ProfileUpdate,
    PublicInfo,
)
from app.services import subscription
from app.services.auth import me_out
from app.services.social import SocialVerifier, get_social_verifier

router = APIRouter(prefix="/me", tags=["me"])


@router.get("", response_model=MeOut, summary="The authenticated account")
async def get_me(user: User = Depends(get_current_user)) -> MeOut:
    return me_out(user)


def _profile(user: User) -> ProfileOut:
    return ProfileOut(
        id=user.id,
        display_name=user.display_name,
        public_info=PublicInfo(**(user.public_info or {})),
        friends_info=FriendsInfo(**(user.friends_info or {})),
        private_info=PrivateInfo(**(user.private_info or {})),
        music_preferences=MusicPreferences(**(user.music_preferences or {})),
    )


@router.get("/profile", response_model=ProfileOut, summary="My full profile (every section)")
async def get_profile(user: User = Depends(get_current_user)) -> ProfileOut:
    return _profile(user)


@router.patch(
    "/profile",
    response_model=ProfileOut,
    summary="Update display name, public / friends-only / private info and music preferences",
)
async def update_profile(
    body: ProfileUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProfileOut:
    if body.display_name is not None:
        user.display_name = body.display_name.strip()
    for section in ("public_info", "friends_info", "private_info", "music_preferences"):
        value = getattr(body, section)
        if value is not None:
            setattr(user, section, value.model_dump(mode="json", exclude_none=True))
    await db.commit()
    return _profile(user)


@router.post(
    "/social/{provider}",
    response_model=MeOut,
    summary="Link a Google or Facebook account to the authenticated account",
    responses={409: {"description": "Already linked, or used by another account"}},
)
async def link_social(
    provider: Literal["google", "facebook"],
    body: SocialIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    verifier: SocialVerifier = Depends(get_social_verifier),
) -> MeOut:
    if any(a.provider == provider for a in user.social_accounts):
        raise AppError(409, "already_linked", f"A {provider} account is already linked")
    identity = await verifier.verify(provider, body.token)
    owner = (
        await db.execute(
            select(SocialAccount.user_id).where(
                SocialAccount.provider == provider, SocialAccount.provider_uid == identity.uid
            )
        )
    ).scalar_one_or_none()
    if owner is not None:
        raise AppError(409, "social_account_in_use", "This account is linked to another user")
    user.social_accounts.append(
        SocialAccount(provider=provider, provider_uid=identity.uid, email=identity.email)
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        raise AppError(409, "social_account_in_use", "This account is already linked") from exc
    return me_out(user)


@router.delete("/social/{provider}", response_model=MeOut, summary="Unlink a social account")
async def unlink_social(
    provider: Literal["google", "facebook"],
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MeOut:
    account = next((a for a in user.social_accounts if a.provider == provider), None)
    if account is None:
        raise AppError(404, "not_linked", f"No {provider} account is linked")
    if user.password_hash is None and len(user.social_accounts) == 1:
        raise AppError(
            409, "last_login_method", "Set a password before removing your only login method"
        )
    user.social_accounts.remove(account)
    await db.commit()
    return me_out(user)


async def _subscription(db: AsyncSession, user: User) -> SubscriptionOut:
    return SubscriptionOut(
        plan=user.plan,  # type: ignore[arg-type]
        limits=SubscriptionLimits(**subscription.limits(user.plan)),
        usage=await subscription.usage(db, user.id),
        updated_at=user.plan_updated_at,
    )


@router.get("/subscription", response_model=SubscriptionOut, summary="My plan, limits and usage")
async def get_subscription(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> SubscriptionOut:
    return await _subscription(db, user)


@router.put(
    "/subscription",
    response_model=SubscriptionOut,
    summary="Switch between the free and premium plans (payment simulated)",
)
async def set_subscription(
    body: SubscriptionIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SubscriptionOut:
    if user.plan != body.plan:
        user.plan = body.plan
        user.plan_updated_at = utcnow()
        await db.commit()
    return await _subscription(db, user)
