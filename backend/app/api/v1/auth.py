from datetime import timedelta
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Form, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deps import ClientInfo, client_info, get_current_user
from app.core.errors import AppError
from app.core.ratelimit import rate_limit
from app.core.security import hash_password_async, needs_rehash, verify_password_async
from app.db.base import utcnow
from app.db.session import get_db
from app.models import SocialAccount, User
from app.schemas.auth import (
    ChangePasswordIn,
    EmailIn,
    LoginIn,
    Message,
    RefreshIn,
    RegisterIn,
    ResetPasswordIn,
    SocialIn,
    TokenIn,
    TokenPair,
)
from app.services import auth as auth_service
from app.services.devices import register_device
from app.services.social import SocialVerifier, get_social_verifier

router = APIRouter(prefix="/auth", tags=["auth"])
pages = Jinja2Templates(directory=Path(__file__).resolve().parents[2] / "templates")

ACCEPTED = "If an account exists for this e-mail, a message has been sent."


async def _user_by_email(db: AsyncSession, email: str) -> User | None:
    return (
        await db.execute(select(User).where(func.lower(User.email) == email.lower()))
    ).scalar_one_or_none()


@router.post(
    "/register",
    status_code=201,
    response_model=Message,
    dependencies=[Depends(rate_limit("register", settings.auth_rate_limit_per_minute))],
    summary="Create an account with e-mail and password (sends a confirmation e-mail)",
)
async def register(
    body: RegisterIn, background: BackgroundTasks, db: AsyncSession = Depends(get_db)
) -> Message:
    if await _user_by_email(db, body.email):
        raise AppError(409, "email_taken", "An account already uses this e-mail")
    user = User(
        email=body.email.lower(),
        password_hash=await hash_password_async(body.password),
        display_name=body.display_name.strip(),
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError as exc:
        raise AppError(409, "email_taken", "An account already uses this e-mail") from exc
    raw = await auth_service.create_email_token(db, user, "verify")
    await db.commit()
    background.add_task(auth_service.send_verification, user, raw)
    return Message(message="Account created. Check your mailbox to confirm your e-mail.")


@router.post(
    "/login",
    response_model=TokenPair,
    dependencies=[Depends(rate_limit("login", settings.auth_rate_limit_per_minute))],
    summary="Log in with e-mail and password",
    responses={
        401: {"description": "Wrong credentials"},
        403: {"description": "E-mail not confirmed yet (code email_not_verified)"},
        423: {"description": "Account temporarily locked after too many failures"},
    },
)
async def login(
    body: LoginIn, db: AsyncSession = Depends(get_db), info: ClientInfo = Depends(client_info)
) -> TokenPair:
    user = await _user_by_email(db, body.email)
    if user and user.locked_until and user.locked_until > utcnow():
        raise AppError(423, "account_locked", "Too many failed attempts, try again later")
    # End the read transaction: no pooled DB connection is held during the slow hash.
    await db.commit()
    if user is None or not await verify_password_async(body.password, user.password_hash):
        if user is not None:
            failures = (
                await db.execute(
                    update(User)
                    .where(User.id == user.id)
                    .values(failed_login_count=User.failed_login_count + 1)
                    .returning(User.failed_login_count)
                )
            ).scalar_one()
            if failures >= settings.max_failed_logins:
                await db.execute(
                    update(User)
                    .where(User.id == user.id)
                    .values(
                        failed_login_count=0,
                        locked_until=utcnow() + timedelta(minutes=settings.lockout_minutes),
                    )
                )
            await db.commit()
        raise AppError(401, "invalid_credentials", "Wrong e-mail or password")
    if user.password_hash and needs_rehash(user.password_hash):
        user.password_hash = await hash_password_async(body.password)
    if not user.is_active:
        raise AppError(403, "account_disabled", "This account is disabled")
    if not user.email_verified:
        raise AppError(403, "email_not_verified", "Confirm your e-mail before logging in")
    user.failed_login_count = 0
    user.locked_until = None
    device_id = await register_device(db, user.id, info)
    return await auth_service.issue_tokens(db, user, device_id)


@router.post(
    "/social/{provider}",
    response_model=TokenPair,
    dependencies=[Depends(rate_limit("social", settings.auth_rate_limit_per_minute))],
    summary="Sign up or log in with a Google id_token or a Facebook access token",
    responses={409: {"description": "E-mail already used by an account: log in and link it"}},
)
async def social_login(
    provider: Literal["google", "facebook"],
    body: SocialIn,
    db: AsyncSession = Depends(get_db),
    info: ClientInfo = Depends(client_info),
    verifier: SocialVerifier = Depends(get_social_verifier),
) -> TokenPair:
    identity = await verifier.verify(provider, body.token)
    account = (
        await db.execute(
            select(SocialAccount).where(
                SocialAccount.provider == provider, SocialAccount.provider_uid == identity.uid
            )
        )
    ).scalar_one_or_none()
    if account is not None:
        user = await db.get(User, account.user_id)
        assert user is not None
    else:
        if identity.email and await _user_by_email(db, identity.email):
            # Never merge silently: whoever controls that provider account could take over ours.
            raise AppError(
                409,
                "account_exists",
                f"An account already uses this e-mail. Log in, then link {provider} "
                "from your profile.",
            )
        user = User(
            email=identity.email.lower() if identity.email else None,
            email_verified=identity.email_verified,
            display_name=(identity.name or "Music lover")[:64],
        )
        user.social_accounts.append(
            SocialAccount(provider=provider, provider_uid=identity.uid, email=identity.email)
        )
        db.add(user)
        try:
            await db.flush()
        except IntegrityError as exc:
            raise AppError(409, "account_exists", "Account created concurrently, retry") from exc
    if not user.is_active:
        raise AppError(403, "account_disabled", "This account is disabled")
    device_id = await register_device(db, user.id, info)
    return await auth_service.issue_tokens(db, user, device_id)


@router.post(
    "/refresh",
    response_model=TokenPair,
    dependencies=[Depends(rate_limit("refresh", 30))],
    summary="Exchange a refresh token for a new token pair (the old one is revoked)",
)
async def refresh(body: RefreshIn, db: AsyncSession = Depends(get_db)) -> TokenPair:
    return await auth_service.rotate_refresh_token(db, body.refresh_token)


@router.post("/logout", status_code=204, summary="Revoke this session's refresh token")
async def logout(
    body: RefreshIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await auth_service.revoke_refresh_family(db, body.refresh_token, user.id)
    await db.commit()
    return Response(status_code=204)


@router.post("/logout-all", status_code=204, summary="Revoke every session of the account")
async def logout_all(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> Response:
    await auth_service.revoke_all_sessions(db, user)
    await db.commit()
    return Response(status_code=204)


@router.post("/verify-email", response_model=Message, summary="Confirm an e-mail with its token")
async def verify_email(body: TokenIn, db: AsyncSession = Depends(get_db)) -> Message:
    user = await auth_service.consume_email_token(db, body.token, "verify")
    user.email_verified = True
    await db.commit()
    return Message(message="E-mail confirmed, you can log in.")


@router.get(
    "/verify-email",
    response_class=HTMLResponse,
    include_in_schema=False,
)
async def verify_email_page(request: Request, token: str, db: AsyncSession = Depends(get_db)):
    try:
        user = await auth_service.consume_email_token(db, token, "verify")
    except AppError as exc:
        return pages.TemplateResponse(
            request,
            "page.html",
            {"title": "E-mail confirmation", "message": exc.detail["message"], "error": True},
            status_code=400,
        )
    user.email_verified = True
    await db.commit()
    return pages.TemplateResponse(
        request,
        "page.html",
        {"title": "E-mail confirmed", "message": "You can go back to the app and log in."},
    )


@router.post(
    "/resend-verification",
    status_code=202,
    response_model=Message,
    dependencies=[Depends(rate_limit("resend", 5))],
)
async def resend_verification(
    body: EmailIn, background: BackgroundTasks, db: AsyncSession = Depends(get_db)
) -> Message:
    user = await _user_by_email(db, body.email)
    if user and not user.email_verified and user.password_hash:
        raw = await auth_service.create_email_token(db, user, "verify")
        await db.commit()
        background.add_task(auth_service.send_verification, user, raw)
    return Message(message=ACCEPTED)


@router.post(
    "/forgot-password",
    status_code=202,
    response_model=Message,
    dependencies=[Depends(rate_limit("forgot", 5))],
    summary="Send a password reset link (same answer whether the e-mail exists or not)",
)
async def forgot_password(
    body: EmailIn, background: BackgroundTasks, db: AsyncSession = Depends(get_db)
) -> Message:
    user = await _user_by_email(db, body.email)
    if user and user.is_active:
        raw = await auth_service.create_email_token(db, user, "reset")
        await db.commit()
        background.add_task(auth_service.send_reset, user, raw)
    return Message(message=ACCEPTED)


async def _apply_reset(db: AsyncSession, token: str, new_password: str) -> None:
    user = await auth_service.consume_email_token(db, token, "reset")
    user.password_hash = await hash_password_async(new_password)
    user.email_verified = True  # the user just proved they own the mailbox
    user.failed_login_count = 0
    user.locked_until = None
    await auth_service.revoke_all_sessions(db, user)
    await db.commit()


@router.post(
    "/reset-password",
    response_model=Message,
    dependencies=[Depends(rate_limit("reset", 10))],
    summary="Set a new password with the token from the reset e-mail (logs out everywhere)",
)
async def reset_password(body: ResetPasswordIn, db: AsyncSession = Depends(get_db)) -> Message:
    await _apply_reset(db, body.token, body.new_password)
    return Message(message="Password changed, you can log in.")


@router.get("/reset-password", response_class=HTMLResponse, include_in_schema=False)
async def reset_password_page(request: Request, token: str):
    return pages.TemplateResponse(
        request,
        "page.html",
        {"title": "Choose a new password", "reset_token": token, "action": "reset-password/form"},
    )


@router.post(
    "/reset-password/form",
    response_class=HTMLResponse,
    include_in_schema=False,
    dependencies=[Depends(rate_limit("reset", 10))],
)
async def reset_password_form(
    request: Request,
    token: str = Form(max_length=256),
    new_password: str = Form(max_length=128),
    db: AsyncSession = Depends(get_db),
):
    context: dict = {"title": "Choose a new password"}
    try:
        body = ResetPasswordIn(token=token, new_password=new_password)
        await _apply_reset(db, body.token, body.new_password)
    except ValidationError as exc:
        context |= {
            "message": exc.errors()[0]["msg"],
            "error": True,
            "reset_token": token,
            "action": "form",
        }
        return pages.TemplateResponse(request, "page.html", context, status_code=400)
    except AppError as exc:
        context |= {"message": exc.detail["message"], "error": True}
        return pages.TemplateResponse(request, "page.html", context, status_code=400)
    return pages.TemplateResponse(
        request,
        "page.html",
        {"title": "Password changed", "message": "You can go back to the app and log in."},
    )


@router.post(
    "/change-password",
    response_model=TokenPair,
    dependencies=[Depends(rate_limit("change_password", 10))],
    summary="Change (or set) the password. Other sessions are logged out.",
)
async def change_password(
    body: ChangePasswordIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    info: ClientInfo = Depends(client_info),
) -> TokenPair:
    if user.password_hash and not await verify_password_async(
        body.current_password or "", user.password_hash
    ):
        raise AppError(401, "invalid_credentials", "Current password is wrong")
    user.password_hash = await hash_password_async(body.new_password)
    await auth_service.revoke_all_sessions(db, user)
    device_id = await register_device(db, user.id, info)
    return await auth_service.issue_tokens(db, user, device_id)
