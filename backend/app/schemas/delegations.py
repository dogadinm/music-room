import uuid
from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.schemas.users import UserSummary

Command = Literal["play", "pause", "next", "previous", "volume", "play_track"]


class Permissions(BaseModel):
    can_play_pause: bool = True
    can_skip: bool = Field(default=True, description="next / previous / play_track")
    can_volume: bool = False


class DelegationCreate(Permissions):
    user_id: uuid.UUID = Field(description="A friend of the device owner")
    expires_at: datetime | None = None


class DelegationUpdate(BaseModel):
    can_play_pause: bool | None = None
    can_skip: bool | None = None
    can_volume: bool | None = None
    expires_at: datetime | None = None


class DeviceRef(BaseModel):
    id: uuid.UUID
    name: str
    platform: str
    model: str


class DelegationOut(Permissions):
    id: uuid.UUID
    device: DeviceRef
    owner: UserSummary
    delegate: UserSummary
    expires_at: datetime | None
    created_at: datetime


class PlayerTrack(BaseModel):
    track_id: int
    title: str = Field(max_length=255)
    artist: str = Field(max_length=255)
    cover_url: str | None = Field(default=None, max_length=500)
    preview_url: str | None = Field(default=None, max_length=500)


class PlayerState(BaseModel):
    is_playing: bool = False
    track: PlayerTrack | None = None
    position_ms: int = Field(default=0, ge=0)
    volume: int = Field(default=100, ge=0, le=100)
    last_seq: int = Field(default=0, ge=0, description="Last command applied by the device")
    updated_at: datetime | None = None


class CommandIn(BaseModel):
    command: Command
    volume: int | None = Field(default=None, ge=0, le=100)
    track: PlayerTrack | None = None

    @model_validator(mode="after")
    def _arguments(self) -> Self:
        if self.command == "volume" and self.volume is None:
            raise ValueError("volume command requires 'volume'")
        if self.command == "play_track" and self.track is None:
            raise ValueError("play_track command requires 'track'")
        return self


class CommandOut(BaseModel):
    seq: int = Field(description="Monotonic per device: the player ignores older commands")
