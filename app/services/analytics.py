from typing import Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func
from app.database.models import Detection, Vehicle

class AnalyticsEngine:
    async def record_detection(self, session: AsyncSession, detection: Dict[str, Any]):
        # The main event loop handles creating Detections. Analytics can just rely on DB queries.
        pass

    async def get_traffic_density(self, session: AsyncSession, camera_id: str) -> str:
        # Example: count detections in last hour (simplified to total count for now)
        result = await session.execute(
            select(func.count(Detection.id)).where(Detection.camera_id == camera_id)
        )
        count = result.scalar_one_or_none() or 0
        if count > 100:
            return "HIGH"
        elif count > 30:
            return "MEDIUM"
        return "LOW"
        
    async def get_summary(self, session: AsyncSession) -> Dict[str, Any]:
        result_total = await session.execute(select(func.count(Vehicle.id)))
        total_vehicles = result_total.scalar_one_or_none() or 0
        
        result_cameras = await session.execute(
            select(Detection.camera_id, func.count(Detection.id))
            .group_by(Detection.camera_id)
        )
        cameras = {row[0]: row[1] for row in result_cameras.all()}
        
        return {
            "total_vehicles": total_vehicles,
            "cameras": cameras
        }

    async def get_camera_counts(self, session: AsyncSession) -> Dict[str, int]:
        result = await session.execute(
            select(Detection.camera_id, func.count(Detection.id))
            .where(Detection.camera_id.is_not(None))
            .group_by(Detection.camera_id)
        )
        return {camera_id: count for camera_id, count in result.all()}

analytics_engine = AnalyticsEngine()
