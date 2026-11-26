from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import get_db

router = APIRouter(tags=["health"])


class Health(BaseModel):
    status: str
    version: str
    database: bool


@router.get("/health", response_model=Health, summary="Liveness and database check")
async def health(db: AsyncSession = Depends(get_db)) -> Health:
    ok = (await db.execute(text("SELECT 1"))).scalar() == 1
    return Health(status="ok", version=settings.app_version, database=ok)
