from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import ClientInfo, client_info, get_optional_user
from app.core.ratelimit import client_ip, rate_limit
from app.db.session import get_db
from app.models import ActionLog, User
from app.schemas.users import ClientLogBatch

router = APIRouter(prefix="/logs", tags=["logs"])


@router.post(
    "",
    status_code=204,
    dependencies=[Depends(rate_limit("client_logs", 60))],
    summary="Record UI actions that do not call the API (screen views, player buttons...)",
)
async def client_logs(
    body: ClientLogBatch,
    request: Request,
    user: User | None = Depends(get_optional_user),
    info: ClientInfo = Depends(client_info),
    db: AsyncSession = Depends(get_db),
) -> Response:
    for event in body.events:
        db.add(
            ActionLog(
                user_id=user.id if user else None,
                device_id=info.device_id,
                platform=info.platform,
                device_model=info.model,
                app_version=info.app_version,
                action=f"client.{event.action}"[:128],
                method="CLIENT",
                path="client",
                ip=client_ip(request),
                details={
                    "details": event.details,
                    "at": event.at.isoformat() if event.at else None,
                },
            )
        )
    await db.commit()
    return Response(status_code=204)
