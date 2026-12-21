from typing import Dict, Any, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func, text
from app.database.models import Detection, Vehicle, CameraTransition, TrajectoryEvent
from app.config import settings
from app.services.filtering import get_source_filter

class AnalyticsEngine:
    async def get_peak_hours(self, session: AsyncSession) -> List[Dict[str, Any]]:
        # Hour of day in the analytics time zone, so rush hours line up with
        # local clock time rather than UTC.
        timestamp = Detection.timestamp
        if session.bind.dialect.name == 'postgresql':
            timestamp = func.timezone(settings.ANALYTICS_TIMEZONE, Detection.timestamp)
        query = select(
            func.extract('hour', timestamp).label('hour'),
            func.count(Detection.id).label('count')
        ).where(get_source_filter(Detection))\
         .group_by('hour').order_by('hour')
        
        result = await session.execute(query)
        return [{"hour": int(row.hour), "volume": row.count} for row in result.all() if row.hour is not None]
        
    async def get_popular_routes(self, session: AsyncSession) -> List[Dict[str, Any]]:
        query = select(
            CameraTransition.from_camera_id,
            CameraTransition.to_camera_id,
            func.count(CameraTransition.id).label('count')
        ).where(get_source_filter(CameraTransition))\
         .group_by(CameraTransition.from_camera_id, CameraTransition.to_camera_id)\
         .order_by(text('count DESC')).limit(10)
         
        result = await session.execute(query)
        return [{"from": row.from_camera_id, "to": row.to_camera_id, "count": row.count} for row in result.all()]

    async def get_traffic_density(self, session: AsyncSession) -> Dict[str, Any]:
        query = select(
            Detection.camera_id,
            func.count(Detection.id).label('count')
        ).where(get_source_filter(Detection))\
         .group_by(Detection.camera_id)
         
        result = await session.execute(query)
        density = {}
        for row in result.all():
            density[row.camera_id] = row.count
        return density

    async def get_summary(self, session: AsyncSession) -> Dict[str, Any]:
        result_total = await session.execute(
            select(func.count(Vehicle.id))
            .where(get_source_filter(Vehicle))
        )
        total_vehicles = result_total.scalar_one_or_none() or 0
        
        return {
            "total_vehicles": total_vehicles,
            "timezone": settings.ANALYTICS_TIMEZONE,
            "peak_hours": await self.get_peak_hours(session),
            "popular_routes": await self.get_popular_routes(session),
            "traffic_density": await self.get_traffic_density(session)
        }

    async def get_camera_counts(self, session: AsyncSession) -> Dict[str, int]:
        result = await session.execute(
            select(Detection.camera_id, func.count(Detection.id))
            .where(Detection.camera_id.is_not(None))
            .where(get_source_filter(Detection))
            .group_by(Detection.camera_id)
        )
        return {camera_id: count for camera_id, count in result.all()}

analytics_engine = AnalyticsEngine()
