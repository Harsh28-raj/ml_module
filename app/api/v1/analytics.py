from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.database import get_db
from app.services.analytics import analytics_engine

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])

@router.get("/traffic")
async def get_traffic(db: AsyncSession = Depends(get_db)):
    return await analytics_engine.get_summary(db)

@router.get("/cameras")
async def get_cameras_analytics(db: AsyncSession = Depends(get_db)):
    return {"cameras": await analytics_engine.get_camera_counts(db)}
