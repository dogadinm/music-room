import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.users import UserSummary

Visibility = Literal["public", "private"]
EditLicense = Literal["everyone", "invited"]


class PlaylistCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=1000)
    visibility: Visibility = "public"
    edit_license: EditLicense = "everyone"


class PlaylistUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=1000)
    visibility: Visibility | None = None
    edit_license: EditLicense | None = None


class PlaylistSummary(BaseModel):
    id: uuid.UUID
    name: str
    owner: UserSummary
    visibility: Visibility
    edit_license: EditLicense
    version: int
    my_role: Literal["owner", "editor"] | None
    updated_at: datetime


class ItemOut(BaseModel):
    id: uuid.UUID
    position: str = Field(description="Sort items by this key (byte order)")
    track_id: int
    title: str
    artist: str
    album: str | None
    cover_url: str | None
    preview_url: str | None
    duration: int
    added_by: uuid.UUID | None


class PlaylistOut(PlaylistSummary):
    description: str
    can_edit: bool
    items: list[ItemOut]


class AddItemIn(BaseModel):
    track_id: int = Field(gt=0, description="Catalog (Deezer) track id")
    after_item_id: uuid.UUID | None = Field(
        default=None, description="Insert after this item. Omitted: append at the end."
    )
    at_start: bool = Field(default=False, description="Insert at the very beginning")


class MoveItemIn(BaseModel):
    after_item_id: uuid.UUID | None = Field(
        description="Place the item right after this one; null moves it to the beginning"
    )


class OpOut(BaseModel):
    """What happened, as broadcast on ``playlist:<id>`` (type ``playlist.op``)."""

    version: int
    kind: Literal["add", "move", "remove"]
    item_id: uuid.UUID
    item: ItemOut | None = None
