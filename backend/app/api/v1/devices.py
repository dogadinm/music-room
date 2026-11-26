import uuid

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user
from app.core.errors import not_found
from app.db.base import utcnow
from app.db.session import get_db
from app.models import Device, RefreshToken, User
from app.schemas.users import DeviceOut, DeviceUpdate

router = APIRouter(prefix="/devices", tags=["devices"])


async def owned_device(db: AsyncSession, device_id: uuid.UUID, user: User) -> Device:
    device = await db.get(Device, device_id)
    if device is None or device.user_id != user.id:
        raise not_found("Device")
    return device


def _out(device: Device, request: Request) -> DeviceOut:
    out = DeviceOut.model_validate(device)
    out.is_current = str(device.id) == getattr(request.state, "device_uuid", None)
    return out


@router.get("", response_model=list[DeviceOut], summary="Devices attached to my account")
async def list_devices(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DeviceOut]:
    rows = await db.execute(
        select(Device).where(Device.user_id == user.id).order_by(Device.last_seen_at.desc())
    )
    return [_out(d, request) for d in rows.scalars()]


@router.patch("/{device_id}", response_model=DeviceOut, summary="Rename a device")
async def rename_device(
    device_id: uuid.UUID,
    body: DeviceUpdate,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DeviceOut:
    device = await owned_device(db, device_id, user)
    device.name = body.name.strip()
    await db.commit()
    return _out(device, request)


@router.delete("/{device_id}", status_code=204, summary="Detach a device and revoke its sessions")
async def delete_device(
    device_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    device = await owned_device(db, device_id, user)
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.device_id == device.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    await db.delete(device)
    await db.commit()
    return Response(status_code=204)
