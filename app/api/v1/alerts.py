from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from datetime import datetime, timezone

from app.database.database import get_db
from app.database.models import Alert, AlertAction
from app.core.auth import COOKIE, current_user
import uuid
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
        "resolved_at": a.resolved_at,
        "acknowledged_at": a.acknowledged_at, "acknowledged_by": a.acknowledged_by
    }

@router.get("")
async def list_alerts(skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=500), db: AsyncSession = Depends(get_db)):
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
async def resolve_alert(alert_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    user = current_user(request.cookies.get(COOKIE, ''))
    if not user or user['role'] not in ('admin', 'operator'):
        raise HTTPException(403, 'Operator permission required')
    result = await db.execute(select(Alert).where(Alert.id == alert_id, get_source_filter(Alert)).with_for_update())
    alert = result.scalar_one_or_none()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
        
    if alert.resolved_at:
        return {"status": "already_resolved", "alert": format_alert(alert)}
        
    alert.resolved_at = datetime.now(timezone.utc)
    db.add(AlertAction(id=uuid.uuid4().hex, alert_id=alert.id, reviewer=user['username'], action='resolve'))
    await db.commit()
    await db.refresh(alert)
    return {"status": "resolved", "alert": format_alert(alert)}


@router.patch('/{alert_id}/acknowledge')
async def acknowledge_alert(alert_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    user = current_user(request.cookies.get(COOKIE, ''))
    if not user or user['role'] not in ('admin', 'operator'):
        raise HTTPException(403, 'Operator permission required')
    alert = await db.scalar(select(Alert).where(Alert.id == alert_id, get_source_filter(Alert)).with_for_update())
    if alert is None:
        raise HTTPException(404, 'Alert not found')
    if alert.resolved_at:
        raise HTTPException(409, 'Alert is already resolved')
    if alert.acknowledged_at is None:
        alert.acknowledged_at = datetime.now(timezone.utc)
        alert.acknowledged_by = user['username']
        db.add(AlertAction(id=uuid.uuid4().hex, alert_id=alert.id, reviewer=user['username'], action='acknowledge'))
        await db.commit()
    return {'status': 'acknowledged', 'alert': format_alert(alert)}


@router.get('/{alert_id}/history')
async def alert_history(alert_id: str, db: AsyncSession = Depends(get_db)):
    await get_alert(alert_id, db)
    rows = await db.scalars(select(AlertAction).where(AlertAction.alert_id == alert_id).order_by(AlertAction.created_at))
    return list(rows)
