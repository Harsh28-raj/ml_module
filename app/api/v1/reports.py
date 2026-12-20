from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.evidence import evidence_conditions
from app.database.database import get_db
from app.database.models import Detection

router = APIRouter(prefix='/api/v1/reports', tags=['reports'])


@router.get('/evidence')
async def evidence_report(plate: str = Query('', max_length=20), source: Literal['real','demo'] | None = None,
                           camera: str = Query('', max_length=100), vehicle_type: str = Query('', max_length=40),
                           verification: Literal['verified','pending','unreadable','all'] = 'all',
                           start: datetime | None = None, end: datetime | None = None,
                           limit: int = Query(200, ge=1, le=2000), db: AsyncSession = Depends(get_db)):
    conditions = evidence_conditions(plate, source, camera, vehicle_type, verification, start, end)
    columns = [Detection.id, Detection.timestamp, Detection.camera_id, Detection.vehicle_type,
               Detection.source, Detection.plate_text, Detection.plate_confidence,
               Detection.verified_plate, Detection.review_status, Detection.review_version]
    total = await db.scalar(select(func.count()).select_from(Detection).where(*conditions))
    rows = (await db.execute(select(*columns).where(*conditions)
                            .order_by(Detection.timestamp.desc(), Detection.id).limit(limit))).all()
    return {'generated_at': datetime.now(timezone.utc), 'total': total, 'limit': limit,
            'limited': total > limit, 'items': [dict(row._mapping) for row in rows],
            'basis': 'Recorded detections and human review state at generation time; OCR scores are not measured accuracy.'}
