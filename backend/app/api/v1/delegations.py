import json
import uuid

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user
from app.core.errors import AppError, conflict, forbidden, not_found
from app.core.redis import get_redis
from app.db.base import utcnow
from app.db.session import get_db
from app.models import Delegation, Device, User
from app.realtime.hub import channel_authorizer, publish
from app.schemas.delegations import (
    CommandIn,
    CommandOut,
    DelegationCreate,
    DelegationOut,
    DelegationUpdate,
    DeviceRef,
    PlayerState,
)
from app.services import subscription
from app.services.friends import are_friends, summary

router = APIRouter(tags=["delegation"])

PERMISSION_FOR = {
    "play": "can_play_pause",
    "pause": "can_play_pause",
    "next": "can_skip",
    "previous": "can_skip",
    "play_track": "can_skip",
    "volume": "can_volume",
}
STATE_TTL = 24 * 3600


async def _out(db: AsyncSession, d: Delegation) -> DelegationOut:
    device = await db.get(Device, d.device_id)
    owner = await db.get(User, d.owner_id)
    delegate = await db.get(User, d.delegate_id)
    assert device and owner and delegate
    return DelegationOut(
        id=d.id,
        device=DeviceRef(
            id=device.id, name=device.name, platform=device.platform, model=device.model
        ),
        owner=summary(owner),
        delegate=summary(delegate),
        can_play_pause=d.can_play_pause,
        can_skip=d.can_skip,
        can_volume=d.can_volume,
        expires_at=d.expires_at,
        created_at=d.created_at,
    )


async def _my_device(db: AsyncSession, device_id: uuid.UUID, user: User) -> Device:
    device = await db.get(Device, device_id)
    if device is None or device.user_id != user.id:
        raise not_found("Device")
    return device


async def active_delegation(
    db: AsyncSession, device: Device, user_id: uuid.UUID
) -> Delegation | None:
    """The user's license on this device, if still valid (not expired, still friends)."""
    d = (
        await db.execute(
            select(Delegation).where(
                Delegation.device_id == device.id, Delegation.delegate_id == user_id
            )
        )
    ).scalar_one_or_none()
    if d is None or (d.expires_at is not None and d.expires_at <= utcnow()):
        return None
    if not await are_friends(db, device.user_id, user_id):
        return None
    return d


@channel_authorizer("device")
async def _can_watch_device(db: AsyncSession, user: User, resource_id: str) -> bool:
    device = await db.get(Device, uuid.UUID(resource_id))
    if device is None:
        return False
    return device.user_id == user.id or await active_delegation(db, device, user.id) is not None


# --- licenses (owner side) -------------------------------------------------------------


@router.get(
    "/devices/{device_id}/delegations",
    response_model=list[DelegationOut],
    summary="Friends allowed to control this device",
)
async def list_device_delegations(
    device_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DelegationOut]:
    device = await _my_device(db, device_id, user)
    rows = await db.execute(
        select(Delegation).where(Delegation.device_id == device.id).order_by(Delegation.created_at)
    )
    return [await _out(db, d) for d in rows.scalars()]


@router.post(
    "/devices/{device_id}/delegations",
    status_code=201,
    response_model=DelegationOut,
    summary="Give a friend control of this device, with per-device permissions",
)
async def create_delegation(
    device_id: uuid.UUID,
    body: DelegationCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DelegationOut:
    device = await _my_device(db, device_id, user)
    if not await are_friends(db, user.id, body.user_id):
        raise AppError(400, "not_friends", "You can only delegate control to friends")
    existing = await db.scalar(
        select(Delegation.id).where(
            Delegation.device_id == device.id, Delegation.delegate_id == body.user_id
        )
    )
    if existing is not None:
        raise conflict("already_delegated", "This friend already controls this device")
    await subscription.ensure_quota(db, user, "delegates_per_device", device.id)
    d = Delegation(
        device_id=device.id,
        owner_id=user.id,
        delegate_id=body.user_id,
        **body.model_dump(exclude={"user_id"}),
    )
    db.add(d)
    try:
        await db.commit()
    except IntegrityError as exc:
        raise conflict("already_delegated", "This friend already controls this device") from exc
    out = await _out(db, d)
    await publish(f"user:{body.user_id}", "delegation.granted", out.model_dump(mode="json"))
    return out


@router.patch(
    "/devices/{device_id}/delegations/{delegation_id}",
    response_model=DelegationOut,
    summary="Change a friend's permissions on this device",
)
async def update_delegation(
    device_id: uuid.UUID,
    delegation_id: uuid.UUID,
    body: DelegationUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DelegationOut:
    device = await _my_device(db, device_id, user)
    d = await db.get(Delegation, delegation_id)
    if d is None or d.device_id != device.id:
        raise not_found("Delegation")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(d, field, value)
    await db.commit()
    out = await _out(db, d)
    await publish(f"user:{d.delegate_id}", "delegation.updated", out.model_dump(mode="json"))
    return out


@router.delete(
    "/devices/{device_id}/delegations/{delegation_id}",
    status_code=204,
    summary="Revoke a license (owner) or give it up (delegate)",
)
async def delete_delegation(
    device_id: uuid.UUID,
    delegation_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    d = await db.get(Delegation, delegation_id)
    if d is None or d.device_id != device_id or user.id not in (d.owner_id, d.delegate_id):
        raise not_found("Delegation")
    await db.delete(d)
    await db.commit()
    await publish(
        f"user:{d.delegate_id}",
        "delegation.revoked",
        {"id": str(d.id), "device_id": str(device_id)},
    )
    return Response(status_code=204)


# --- remote control (delegate side) ----------------------------------------------------


@router.get(
    "/delegations",
    response_model=list[DelegationOut],
    summary="Devices of my friends that I am allowed to control",
)
async def my_delegations(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[DelegationOut]:
    rows = await db.execute(select(Delegation).where(Delegation.delegate_id == user.id))
    result = []
    for d in rows.scalars():
        device = await db.get(Device, d.device_id)
        if device and await active_delegation(db, device, user.id):
            result.append(await _out(db, d))
    return result


async def _controllable(db: AsyncSession, device_id: uuid.UUID, user: User):
    device = await db.get(Device, device_id)
    if device is None:
        raise not_found("Device")
    if device.user_id == user.id:
        return device, None
    d = await active_delegation(db, device, user.id)
    if d is None:
        raise not_found("Device")
    return device, d


@router.post(
    "/devices/{device_id}/commands",
    status_code=202,
    response_model=CommandOut,
    summary="Send a player command to a device (owner, or friend with the right permission)",
)
async def send_command(
    device_id: uuid.UUID,
    body: CommandIn,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CommandOut:
    device, d = await _controllable(db, device_id, user)
    if d is not None and not getattr(d, PERMISSION_FOR[body.command]):
        raise forbidden(f"Your license on this device does not allow '{body.command}'")
    seq = await get_redis().incr(f"device:{device.id}:seq")
    await publish(
        f"device:{device.id}",
        "device.command",
        {"seq": seq, "from": summary(user).model_dump(mode="json")}
        | body.model_dump(mode="json", exclude_none=True),
    )
    return CommandOut(seq=seq)


@router.put(
    "/devices/{device_id}/state",
    response_model=PlayerState,
    summary="Report the player state (the device itself)",
)
async def put_state(
    device_id: uuid.UUID,
    body: PlayerState,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PlayerState:
    device = await _my_device(db, device_id, user)
    body.updated_at = utcnow()
    await get_redis().set(f"device:{device.id}:state", body.model_dump_json(), ex=STATE_TTL)
    await publish(f"device:{device.id}", "device.state", body.model_dump(mode="json"))
    return body


@router.get(
    "/devices/{device_id}/state",
    response_model=PlayerState,
    summary="Last state reported by a device I own or control",
)
async def get_state(
    device_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PlayerState:
    device, _ = await _controllable(db, device_id, user)
    raw = await get_redis().get(f"device:{device.id}:state")
    return PlayerState(**json.loads(raw)) if raw else PlayerState()
