import uuid

from fastapi import APIRouter, Depends, Response
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user
from app.core.errors import AppError, conflict, not_found
from app.db.session import get_db
from app.models import Friendship, User
from app.realtime.hub import publish
from app.schemas.users import FriendRequestIn, FriendRequestOut, FriendRequestsOut, UserSummary
from app.services import friends as friends_service

router = APIRouter(prefix="/friends", tags=["friends"])


@router.get("", response_model=list[UserSummary], summary="My friends")
async def list_friends(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[UserSummary]:
    ids = await friends_service.friend_ids(db, user.id)
    if not ids:
        return []
    rows = await db.execute(select(User).where(User.id.in_(ids)).order_by(User.display_name))
    return [friends_service.summary(u) for u in rows.scalars()]


@router.get("/requests", response_model=FriendRequestsOut, summary="Pending friend requests")
async def list_requests(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> FriendRequestsOut:
    rows = await db.execute(
        select(Friendship).where(
            Friendship.status == "pending",
            or_(Friendship.requester_id == user.id, Friendship.addressee_id == user.id),
        )
    )
    incoming, outgoing = [], []
    for link in rows.scalars():
        other_id = link.addressee_id if link.requester_id == user.id else link.requester_id
        other = await db.get(User, other_id)
        if other is None:
            continue
        item = FriendRequestOut(
            id=link.id, user=friends_service.summary(other), created_at=link.created_at
        )
        (outgoing if link.requester_id == user.id else incoming).append(item)
    return FriendRequestsOut(incoming=incoming, outgoing=outgoing)


@router.post(
    "/requests",
    status_code=201,
    response_model=FriendRequestOut,
    summary="Send a friend request (accepts it if the other user already asked you)",
)
async def send_request(
    body: FriendRequestIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FriendRequestOut:
    if body.user_id == user.id:
        raise AppError(400, "invalid_request", "You cannot befriend yourself")
    other = await db.get(User, body.user_id)
    if other is None or not other.is_active:
        raise not_found("User")
    link = await friends_service.get_link(db, user.id, other.id)
    if link is not None:
        if link.status == "accepted":
            raise conflict("already_friends", "You are already friends")
        if link.requester_id == user.id:
            raise conflict("request_pending", "Request already sent")
        link.status = "accepted"  # they asked first: mutual interest
    else:
        link = Friendship(requester_id=user.id, addressee_id=other.id)
        db.add(link)
    try:
        await db.commit()
    except IntegrityError as exc:  # both users clicked at the same moment
        raise conflict("request_pending", "A request between you already exists") from exc
    me = friends_service.summary(user).model_dump(mode="json")
    if link.status == "accepted":
        await publish(f"user:{other.id}", "friend.accepted", {"user": me})
    else:
        await publish(f"user:{other.id}", "friend.request", {"id": str(link.id), "user": me})
    return FriendRequestOut(
        id=link.id, user=friends_service.summary(other), created_at=link.created_at
    )


async def _request_for(db: AsyncSession, request_id: uuid.UUID, user: User) -> Friendship:
    link = await db.get(Friendship, request_id, with_for_update=True)
    if (
        link is None
        or link.status != "pending"
        or user.id
        not in (
            link.requester_id,
            link.addressee_id,
        )
    ):
        raise not_found("Friend request")
    return link


@router.post("/requests/{request_id}/accept", response_model=UserSummary)
async def accept_request(
    request_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserSummary:
    link = await _request_for(db, request_id, user)
    if link.addressee_id != user.id:
        raise AppError(403, "forbidden", "Only the recipient can accept a request")
    link.status = "accepted"
    await db.commit()
    other = await db.get(User, link.requester_id)
    assert other is not None
    await publish(
        f"user:{other.id}",
        "friend.accepted",
        {"user": friends_service.summary(user).model_dump(mode="json")},
    )
    return friends_service.summary(other)


@router.delete(
    "/requests/{request_id}", status_code=204, summary="Decline (recipient) or cancel (sender)"
)
async def delete_request(
    request_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    link = await _request_for(db, request_id, user)
    await db.delete(link)
    await db.commit()
    return Response(status_code=204)


@router.delete("/{user_id}", status_code=204, summary="Remove a friend")
async def remove_friend(
    user_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    link = await friends_service.get_link(db, user.id, user_id)
    if link is None or link.status != "accepted":
        raise not_found("Friend")
    await db.delete(link)
    await db.commit()
    return Response(status_code=204)
