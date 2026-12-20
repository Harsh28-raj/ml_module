from fastapi import APIRouter, Depends, Query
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


@router.get('/line-crossings')
async def get_line_crossings(camera: str | None = Query(None, max_length=100),
                             session: AsyncSession = Depends(get_db)):
    from sqlalchemy import select, func
    from app.database.models import LineCrossing
    from app.services.filtering import get_source_filter
    conditions = [get_source_filter(LineCrossing)]
    if camera:
        conditions.append(LineCrossing.camera_id == camera)
    columns = [LineCrossing.camera_id, LineCrossing.line_id, LineCrossing.line_name,
               LineCrossing.direction, LineCrossing.source, LineCrossing.calibration_version]
    rows = (await session.execute(select(*columns, func.count().label('count')).where(*conditions)
                                   .group_by(*columns).order_by(LineCrossing.camera_id).limit(1001))).all()
    return {'items': [dict(row._mapping) for row in rows[:1000]], 'limited': len(rows) > 1000,
            'basis': 'Configured finite-line crossings of tracked vehicle centers, grouped by source and calibration version.'}
