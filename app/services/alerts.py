from typing import Dict, Any, List
import uuid
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models import Alert

class AlertEngine:
    async def check_detection(self, session: AsyncSession, detection: Dict[str, Any], vehicle_id: str):
        plate_text = detection.get('plate', {}).get('text')
        camera_id = detection.get('camera_id')

        # 1. BEL Requirement: Blacklisted Vehicle Alert
        if plate_text:
            from sqlalchemy import text
            try:
                res = await session.execute(
                    text("SELECT reason FROM blacklisted_vehicles WHERE UPPER(\"plateNumber\") = UPPER(:plate) LIMIT 1"),
                    {"plate": plate_text}
                )
                blacklist_row = res.fetchone()
                if blacklist_row:
                    await self.create_alert(
                        session=session,
                        type="BLACKLISTED_VEHICLE",
                        severity="CRITICAL",
                        message=f"🚨 Blacklisted Vehicle Detected! Plate: {plate_text}. Reason: {blacklist_row[0]}",
                        vehicle_id=vehicle_id,
                        camera_id=camera_id
                    )
            except Exception as e:
                pass

        # 2. Low OCR confidence Alert
        plate_conf = detection.get('plate', {}).get('confidence')
        if plate_conf is not None and plate_conf < 0.5:
            await self.create_alert(
                session=session,
                type="LOW_OCR_CONFIDENCE",
                severity="LOW",
                message=f"Low OCR confidence ({plate_conf:.2f}) for vehicle {vehicle_id}",
                vehicle_id=vehicle_id,
                camera_id=camera_id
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
