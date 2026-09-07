from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from datetime import datetime, timezone

from app.database.database import get_db
from app.database.models import Alert
from app.services.filtering import get_source_filter


router = APIRouter(prefix="/api/v1/alerts", tags=["alerts"])

def format_alert(a):
    if not a: return None
    return {
        "id": a.id,
        "vehicle_id": a.vehicle_id,
        "camera_id": a.camera_id,
        "type": a.type,
        "severity": a.severity,
        "message": a.message,
        "metadata_json": a.metadata_json,
        "source": a.source,
        "created_at": a.created_at,
        "resolved_at": a.resolved_at
    }

@router.get("")
async def list_alerts(skip: int = 0, limit: int = 50, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Alert).where(get_source_filter(Alert)).order_by(Alert.created_at.desc()).offset(skip).limit(limit)
    )
    return [format_alert(a) for a in result.scalars().all()]

@router.get("/{alert_id}")
async def get_alert(alert_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Alert).where(Alert.id == alert_id, get_source_filter(Alert)))
    alert = result.scalar_one_or_none()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    return format_alert(alert)

@router.patch("/{alert_id}/resolve")
async def resolve_alert(alert_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Alert).where(Alert.id == alert_id))
    alert = result.scalar_one_or_none()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
        
    if alert.resolved_at:
        return {"status": "already_resolved", "alert": format_alert(alert)}
        
    alert.resolved_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(alert)
    return {"status": "resolved", "alert": format_alert(alert)}
