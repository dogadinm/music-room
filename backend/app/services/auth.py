import uuid
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import AppError
from app.core.security import create_access_token, new_opaque_token, sha256
from app.db.base import utcnow
from app.models import EmailToken, RefreshToken, User
from app.schemas.auth import MeOut, TokenPair
from app.services.mailer import send_template


def me_out(user: User) -> MeOut:
    return MeOut(
        id=user.id,
        email=user.email,
        email_verified=user.email_verified,
        display_name=user.display_name,
        has_password=user.password_hash is not None,
        plan=user.plan,  # type: ignore[arg-type]
        linked_providers=sorted(a.provider for a in user.social_accounts),
        created_at=user.created_at,
    )


async def issue_tokens(
    db: AsyncSession,
    user: User,
    device_id: uuid.UUID | None,
    family_id: uuid.UUID | None = None,
) -> TokenPair:
    raw_refresh = new_opaque_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            family_id=family_id or uuid.uuid4(),
            token_hash=sha256(raw_refresh),
            device_id=device_id,
            expires_at=utcnow() + timedelta(days=settings.refresh_token_ttl_days),
        )
    )
    access, ttl = create_access_token(user.id, user.token_version, device_id)
    await db.commit()
    await db.refresh(user, ["social_accounts"])
    return TokenPair(
        access_token=access, refresh_token=raw_refresh, expires_in=ttl, user=me_out(user)
    )


async def rotate_refresh_token(db: AsyncSession, raw: str) -> TokenPair:
    invalid = AppError(401, "invalid_refresh_token", "Refresh token is invalid or expired")
    token = (
        await db.execute(
            select(RefreshToken).where(RefreshToken.token_hash == sha256(raw)).with_for_update()
        )
    ).scalar_one_or_none()
    if token is None:
        raise invalid
    if token.revoked_at is not None:
        # A rotated token came back: someone else holds a copy. Kill the whole session family.
        await db.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == token.family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=utcnow())
        )
        await db.commit()
        raise AppError(401, "refresh_token_reused", "Session revoked: refresh token reuse detected")
    if token.expires_at < utcnow():
        raise invalid
    user = await db.get(User, token.user_id)
    if user is None or not user.is_active:
        raise invalid
    token.revoked_at = utcnow()
    return await issue_tokens(db, user, token.device_id, family_id=token.family_id)


async def revoke_refresh_family(db: AsyncSession, raw: str, user_id: uuid.UUID) -> None:
    token = (
        await db.execute(select(RefreshToken).where(RefreshToken.token_hash == sha256(raw)))
    ).scalar_one_or_none()
    if token is None or token.user_id != user_id:
        return
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == token.family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


async def revoke_all_sessions(db: AsyncSession, user: User) -> None:
    """Invalidate every access token (token_version) and refresh token of the user."""
    user.token_version += 1
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


async def create_email_token(db: AsyncSession, user: User, purpose: str) -> str:
    # Only the latest link of a given purpose stays valid.
    await db.execute(
        update(EmailToken)
        .where(
            EmailToken.user_id == user.id,
            EmailToken.purpose == purpose,
            EmailToken.used_at.is_(None),
        )
        .values(used_at=utcnow())
    )
    ttl = (
        timedelta(hours=settings.email_token_ttl_hours)
        if purpose == "verify"
        else timedelta(minutes=settings.reset_token_ttl_minutes)
    )
    raw = new_opaque_token()
    db.add(
        EmailToken(
            user_id=user.id, purpose=purpose, token_hash=sha256(raw), expires_at=utcnow() + ttl
        )
    )
    return raw


async def consume_email_token(db: AsyncSession, raw: str, purpose: str) -> User:
    token = (
        await db.execute(
            select(EmailToken)
            .where(EmailToken.token_hash == sha256(raw), EmailToken.purpose == purpose)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if token is None or token.used_at is not None or token.expires_at < utcnow():
        raise AppError(400, "invalid_token", "This link is invalid or has expired")
    token.used_at = utcnow()
    user = await db.get(User, token.user_id)
    if user is None:
        raise AppError(400, "invalid_token", "This link is invalid or has expired")
    return user


async def send_verification(user: User, raw: str) -> None:
    await send_template(
        user.email or "",
        "Confirm your Music Room e-mail",
        "verify",
        name=user.display_name,
        link=f"{settings.public_base_url}/api/v1/auth/verify-email?token={raw}",
        hours=settings.email_token_ttl_hours,
    )


async def send_reset(user: User, raw: str) -> None:
    await send_template(
        user.email or "",
        "Reset your Music Room password",
        "reset",
        name=user.display_name,
        token=raw,
        link=f"{settings.public_base_url}/api/v1/auth/reset-password?token={raw}",
        minutes=settings.reset_token_ttl_minutes,
    )
