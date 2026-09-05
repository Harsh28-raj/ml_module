from fastapi import APIRouter
from app.services.analytics import analytics_engine

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])

@router.get("/traffic")
def get_traffic():
    return analytics_engine.get_summary()

@router.get("/cameras")
def get_cameras_analytics():
    return {"cameras": analytics_engine.camera_counts}
