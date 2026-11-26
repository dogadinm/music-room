import uuid

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import ClientInfo
from app.db.base import utcnow
from app.models import Device


async def register_device(
    db: AsyncSession, user_id: uuid.UUID, info: ClientInfo
) -> uuid.UUID | None:
    """Create or refresh the caller's device. Returns its id, or None without X-Device-Id."""
    if not info.device_id:
        return None
    stmt = (
        insert(Device)
        .values(
            id=uuid.uuid4(),
            user_id=user_id,
            client_id=info.device_id,
            name=info.model if info.model != "unknown" else "My device",
            platform=info.platform,
            model=info.model,
            app_version=info.app_version,
            last_seen_at=utcnow(),
        )
        .on_conflict_do_update(
            constraint="uq_device_user_client",
            set_={
                "platform": info.platform,
                "model": info.model,
                "app_version": info.app_version,
                "last_seen_at": utcnow(),
            },
        )
        .returning(Device.id)
    )
    return (await db.execute(stmt)).scalar_one()
