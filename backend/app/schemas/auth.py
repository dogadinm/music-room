import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator


def _check_password(value: str) -> str:
    if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
        raise ValueError("password must contain at least one letter and one digit")
    return value


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=2, max_length=64)

    _pw = field_validator("password")(_check_password)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class SocialIn(BaseModel):
    token: str = Field(
        min_length=10,
        max_length=8192,
        description="Google: id_token. Facebook: user access token.",
    )


class RefreshIn(BaseModel):
    refresh_token: str = Field(max_length=256)


class EmailIn(BaseModel):
    email: EmailStr


class TokenIn(BaseModel):
    token: str = Field(max_length=256)


class ResetPasswordIn(BaseModel):
    token: str = Field(max_length=256)
    new_password: str = Field(min_length=8, max_length=128)

    _pw = field_validator("new_password")(_check_password)


class ChangePasswordIn(BaseModel):
    current_password: str | None = Field(
        default=None, max_length=128, description="Not required if the account has no password"
    )
    new_password: str = Field(min_length=8, max_length=128)

    _pw = field_validator("new_password")(_check_password)


class MeOut(BaseModel):
    id: uuid.UUID
    email: str | None
    email_verified: bool
    display_name: str
    has_password: bool
    plan: Literal["free", "premium"] = "free"
    linked_providers: list[Literal["google", "facebook"]]
    created_at: datetime


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(description="Access token lifetime in seconds")
    user: MeOut


class Message(BaseModel):
    message: str


class SubscriptionLimits(BaseModel):
    playlists: int | None = Field(description="null = unlimited")
    events: int | None
    delegates_per_device: int | None


class SubscriptionOut(BaseModel):
    plan: Literal["free", "premium"]
    limits: SubscriptionLimits
    usage: dict[str, int]
    updated_at: datetime | None


class SubscriptionIn(BaseModel):
    plan: Literal["free", "premium"]
    payment_token: str | None = Field(
        default=None,
        max_length=4096,
        description="Store receipt. Simulated: not checked in this project.",
    )
