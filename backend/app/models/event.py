import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    PrimaryKeyConstraint,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamped, UUIDPk, utcnow


class Event(UUIDPk, Timestamped, Base):
    """A place where people vote for the next track (Music Track Vote)."""

    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint("visibility IN ('public', 'private')", name="visibility"),
        CheckConstraint("vote_license IN ('everyone', 'invited', 'geo_time')", name="license"),
        UniqueConstraint("beacon_major", "beacon_minor", name="uq_events_beacon"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str] = mapped_column(String(1000), default="")
    visibility: Mapped[str] = mapped_column(String(16), default="public")
    vote_license: Mapped[str] = mapped_column(String(16), default="everyone")
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    radius_m: Mapped[int | None] = mapped_column(Integer)
    vote_starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    vote_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    address: Mapped[str] = mapped_column(String(255), default="", server_default="")
    genres: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    # iBeacon identity (proximity UUID is global, see settings.beacon_uuid).
    beacon_major: Mapped[int | None] = mapped_column(Integer)
    beacon_minor: Mapped[int | None] = mapped_column(Integer)
    current_track_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("event_tracks.id", ondelete="SET NULL", use_alter=True),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class EventMember(Base):
    """Owner and invited users of an event."""

    __tablename__ = "event_members"
    __table_args__ = (PrimaryKeyConstraint("event_id", "user_id"),)

    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("events.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(16), default="guest")  # owner | guest
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class EventTrack(UUIDPk, Timestamped, Base):
    """A track suggested in an event: queued -> playing -> played."""

    __tablename__ = "event_tracks"
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'playing', 'played')", name="status"),
        # The same catalog track can be queued only once at a time: two simultaneous
        # suggestions collapse into one row (the second one becomes a vote).
        Index(
            "uq_event_tracks_queued",
            "event_id",
            "track_id",
            unique=True,
            postgresql_where=text("status = 'queued'"),
        ),
        Index("ix_event_tracks_queue", "event_id", "status", "score", "created_at"),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("events.id", ondelete="CASCADE")
    )
    track_id: Mapped[int] = mapped_column(BigInteger)
    title: Mapped[str] = mapped_column(String(255))
    artist: Mapped[str] = mapped_column(String(255))
    album: Mapped[str | None] = mapped_column(String(255))
    cover_url: Mapped[str | None] = mapped_column(String(500))
    preview_url: Mapped[str | None] = mapped_column(String(500))
    duration: Mapped[int] = mapped_column(Integer, default=0)
    suggested_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    score: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default="queued")
    played_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Vote(Base):
    """One vote per user and track: the primary key makes double voting impossible."""

    __tablename__ = "votes"
    __table_args__ = (PrimaryKeyConstraint("event_track_id", "user_id"),)

    event_track_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("event_tracks.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
