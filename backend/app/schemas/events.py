import uuid
from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.schemas.users import UserSummary

Visibility = Literal["public", "private"]
VoteLicense = Literal["everyone", "invited", "geo_time"]


class GeoTimeFields(BaseModel):
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    radius_m: int | None = Field(default=None, ge=10, le=50_000)
    vote_starts_at: datetime | None = None
    vote_ends_at: datetime | None = None


class EventCreate(GeoTimeFields):
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=1000)
    address: str = Field(default="", max_length=255, description="How to get there")
    genres: list[str] = Field(default_factory=list, max_length=10)
    visibility: Visibility = "public"
    vote_license: VoteLicense = "everyone"

    @model_validator(mode="after")
    def _geo_time_complete(self) -> Self:
        if self.vote_license == "geo_time":
            check_geo_time(self)
        return self


class EventUpdate(GeoTimeFields):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=1000)
    address: str | None = Field(default=None, max_length=255)
    genres: list[str] | None = Field(default=None, max_length=10)
    visibility: Visibility | None = None
    vote_license: VoteLicense | None = None


def check_geo_time(fields: GeoTimeFields) -> None:
    required = ("latitude", "longitude", "radius_m", "vote_starts_at", "vote_ends_at")
    missing = [name for name in required if getattr(fields, name) is None]
    if missing:
        raise ValueError(f"geo_time license requires {', '.join(missing)}")
    assert fields.vote_starts_at and fields.vote_ends_at
    if fields.vote_starts_at >= fields.vote_ends_at:
        raise ValueError("vote_starts_at must be before vote_ends_at")


class EventOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    address: str = ""
    genres: list[str] = []
    owner: UserSummary
    visibility: Visibility
    vote_license: VoteLicense
    latitude: float | None
    longitude: float | None
    radius_m: int | None
    vote_starts_at: datetime | None
    vote_ends_at: datetime | None
    my_role: Literal["owner", "guest"] | None
    created_at: datetime


class EventSummary(BaseModel):
    id: uuid.UUID
    name: str
    owner: UserSummary
    visibility: Visibility
    vote_license: VoteLicense
    my_role: Literal["owner", "guest"] | None


class Position(BaseModel):
    """Where the voter is: required by events with a geo_time license."""

    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)


class SuggestIn(Position):
    track_id: int = Field(gt=0, description="Catalog (Deezer) track id")


class EventTrackOut(BaseModel):
    id: uuid.UUID
    track_id: int
    title: str
    artist: str
    album: str | None
    cover_url: str | None
    preview_url: str | None
    duration: int
    score: int
    status: Literal["queued", "playing", "played"]
    suggested_by: uuid.UUID | None
    voted_by_me: bool = False
    created_at: datetime


class QueueOut(BaseModel):
    event_id: uuid.UUID
    now_playing: EventTrackOut | None
    tracks: list[EventTrackOut] = Field(description="Queued tracks, most voted first")


class VoteOut(BaseModel):
    track: EventTrackOut
    changed: bool = Field(description="False when the call did nothing (already voted...)")


class NextIn(BaseModel):
    expected_current_id: uuid.UUID | None = Field(
        description="The track the caller believes is playing; protects against double skips"
    )


class MemberIn(BaseModel):
    user_id: uuid.UUID


class MemberOut(BaseModel):
    user: UserSummary
    role: Literal["owner", "guest", "editor"]
    created_at: datetime


class BeaconOut(BaseModel):
    uuid: str = Field(description="iBeacon proximity UUID to configure on the beacon")
    major: int
    minor: int


class NearbyEventOut(EventOut):
    distance_m: int | None = None
