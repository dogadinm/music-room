import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamped, UUIDPk


class Friendship(UUIDPk, Timestamped, Base):
    """A friend request (pending) or a friendship (accepted). One row per pair of users."""

    __tablename__ = "friendships"
    __table_args__ = (CheckConstraint("requester_id <> addressee_id", name="not_self"),)

    requester_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    addressee_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | accepted


# At most one row per unordered pair {a, b}: A->B and B->A requests cannot coexist.
Index(
    "uq_friendship_pair",
    func.least(Friendship.requester_id, Friendship.addressee_id),
    func.greatest(Friendship.requester_id, Friendship.addressee_id),
    unique=True,
)
