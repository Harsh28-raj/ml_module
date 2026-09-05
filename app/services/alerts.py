from typing import Dict, Any, List
import uuid
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models import Alert

class AlertEngine:
    async def check_detection(self, session: AsyncSession, detection: Dict[str, Any], vehicle_id: str):
        # Example rule: Low OCR confidence for a detected plate
        plate_conf = detection.get('plate', {}).get('confidence')
        if plate_conf is not None and plate_conf < 0.6:
            await self.create_alert(
                session=session,
                type="LOW_OCR_CONFIDENCE",
                severity="LOW",
                message=f"Low OCR confidence ({plate_conf}) for vehicle {vehicle_id}",
                vehicle_id=vehicle_id,
                camera_id=detection.get('camera_id')
            )

    async def create_alert(self, session: AsyncSession, type: str, severity: str, message: str, vehicle_id: str = None, camera_id: str = None):
        alert = Alert(
            id=f"alert_{uuid.uuid4().hex[:8]}",
            type=type,
            severity=severity,
            message=message,
            vehicle_id=vehicle_id,
            camera_id=camera_id,
            created_at=datetime.now(timezone.utc)
        )
        session.add(alert)
        await session.commit()
        return alert

alert_engine = AlertEngine()
