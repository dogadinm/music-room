import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PublicInfo(BaseModel):
    """Visible to every user."""

    model_config = ConfigDict(extra="forbid")
    bio: str | None = Field(default=None, max_length=500)
    avatar_url: str | None = Field(default=None, max_length=500, pattern=r"^https?://")
    city: str | None = Field(default=None, max_length=64)


class FriendsInfo(BaseModel):
    """Visible to the user's friends only."""

    model_config = ConfigDict(extra="forbid")
    real_name: str | None = Field(default=None, max_length=128)
    birthday: date | None = None
    contact: str | None = Field(default=None, max_length=255)


class PrivateInfo(BaseModel):
    """Visible to the user only."""

    model_config = ConfigDict(extra="forbid")
    phone: str | None = Field(default=None, max_length=32)
    address: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=1000)


class MusicPreferences(BaseModel):
    """Public: used to find people with the same musical tastes."""

    model_config = ConfigDict(extra="forbid")
    genres: list[str] = Field(default_factory=list, max_length=20)
    artists: list[str] = Field(default_factory=list, max_length=20)


class ProfileOut(BaseModel):
    id: uuid.UUID
    display_name: str
    public_info: PublicInfo
    friends_info: FriendsInfo
    private_info: PrivateInfo
    music_preferences: MusicPreferences


class ProfileUpdate(BaseModel):
    """Every section given replaces the stored one; omitted sections are unchanged."""

    model_config = ConfigDict(extra="forbid")
    display_name: str | None = Field(default=None, min_length=2, max_length=64)
    public_info: PublicInfo | None = None
    friends_info: FriendsInfo | None = None
    private_info: PrivateInfo | None = None
    music_preferences: MusicPreferences | None = None


Relation = Literal["self", "friend", "request_sent", "request_received", "none"]


class UserSummary(BaseModel):
    id: uuid.UUID
    display_name: str
    avatar_url: str | None = None


class UserProfileOut(BaseModel):
    """Another user's profile, filtered according to the relation with the caller."""

    id: uuid.UUID
    display_name: str
    relation: Relation
    public_info: PublicInfo
    music_preferences: MusicPreferences
    friends_info: FriendsInfo | None = Field(
        default=None, description="Only for friends and for yourself"
    )
    private_info: PrivateInfo | None = Field(default=None, description="Only for yourself")


class FriendRequestIn(BaseModel):
    user_id: uuid.UUID


class FriendRequestOut(BaseModel):
    id: uuid.UUID
    user: UserSummary
    created_at: datetime


class FriendRequestsOut(BaseModel):
    incoming: list[FriendRequestOut]
    outgoing: list[FriendRequestOut]


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    platform: str
    model: str
    app_version: str
    last_seen_at: datetime
    is_current: bool = False


class DeviceUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=64)


class ClientLogEvent(BaseModel):
    action: str = Field(min_length=1, max_length=128, examples=["screen.open.event"])
    details: dict | None = None
    at: datetime | None = None


class ClientLogBatch(BaseModel):
    events: list[ClientLogEvent] = Field(min_length=1, max_length=50)
