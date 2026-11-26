import uuid
from dataclasses import dataclass

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.ratelimit import hit
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import User

bearer = HTTPBearer(auto_error=False, description="Access token from /auth/login")

AUTHENTICATED_REQUESTS_PER_MINUTE = 600


@dataclass(frozen=True)
class ClientInfo:
    """What the app tells us about itself. Logged with every action."""

    device_id: str | None
    platform: str
    model: str
    app_version: str


def client_info(
    x_device_id: str | None = Header(default=None, max_length=128),
    x_platform: str | None = Header(default=None, max_length=32),
    x_device_model: str | None = Header(default=None, max_length=64),
    x_app_version: str | None = Header(default=None, max_length=32),
) -> ClientInfo:
    return ClientInfo(
        device_id=x_device_id,
        platform=x_platform or "unknown",
        model=x_device_model or "unknown",
        app_version=x_app_version or "unknown",
    )


def _unauthorized(message: str = "Authentication required") -> AppError:
    error = AppError(401, "unauthorized", message)
    error.headers = {"WWW-Authenticate": "Bearer"}
    return error


async def user_from_token(db: AsyncSession, token: str) -> tuple[User, dict]:
    payload = decode_access_token(token)
    if payload is None:
        raise _unauthorized("Invalid or expired access token")
    user = await db.get(User, uuid.UUID(payload["sub"]))
    if user is None or not user.is_active or user.token_version != payload.get("tv"):
        raise _unauthorized("Session is no longer valid")
    return user, payload


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    if credentials is None:
        raise _unauthorized()
    user, payload = await user_from_token(db, credentials.credentials)
    # Give the pooled connection back right away: handlers that wait (resource locks,
    # catalog calls) must not hold one. ``user`` stays usable (expire_on_commit=False).
    await db.commit()
    await hit(f"user:{user.id}", AUTHENTICATED_REQUESTS_PER_MINUTE, 60)
    request.state.user_id = user.id
    request.state.device_uuid = payload.get("did")
    return user


async def get_optional_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: AsyncSession = Depends(get_db),
) -> User | None:
    if credentials is None:
        return None
    return await get_current_user(request, credentials, db)
