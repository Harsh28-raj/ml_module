from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.database import get_db
from app.services.analytics import analytics_engine

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])

@router.get("/traffic")
async def get_traffic(session: AsyncSession = Depends(get_db)):
    return await analytics_engine.get_summary(session)

@router.get("/cameras")
async def get_cameras_analytics(session: AsyncSession = Depends(get_db)):
    # get_camera_counts rather than get_summary: it is the one grouped query
    # this endpoint needs, and it skips rows with no camera_id.
    return {"cameras": await analytics_engine.get_camera_counts(session)}
