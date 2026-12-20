from typing import Dict, Any, List
import uuid
from datetime import datetime, timezone, timedelta
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models import Alert

class AlertEngine:
    async def check_detection(self, session: AsyncSession, detection: Dict[str, Any], vehicle_id: str):
        plate_text = detection.get('plate', {}).get('text')
        camera_id = detection.get('camera_id')
        source = detection.get('source', 'real')

        if plate_text:
            from sqlalchemy import select, func, or_
            from app.database.models import BlacklistedVehicle
            result = await session.execute(select(BlacklistedVehicle).where(
                func.upper(BlacklistedVehicle.plate_number) == plate_text.upper(),
                or_(BlacklistedVehicle.expires_at.is_(None), BlacklistedVehicle.expires_at > datetime.now(timezone.utc))))
            entry = result.scalar_one_or_none()
            if entry:
                await self.create_alert(session, "BLACKLISTED_VEHICLE", "CRITICAL",
                    f"Watchlist plate match {plate_text}: {entry.reason}", vehicle_id, camera_id, source,
                    {'plate': plate_text, 'event_id': detection.get('event_id'),
                     'verification': 'human' if detection.get('human_verified') else 'automatic_consensus'})

        # 2. Low OCR confidence Alert
        plate_conf = detection.get('plate', {}).get('confidence')
        if plate_conf is not None and plate_conf < 0.5:
            await self.create_alert(
                session=session,
                type="LOW_OCR_CONFIDENCE",
                severity="LOW",
                message=f"Low OCR confidence ({plate_conf:.2f}) for vehicle {vehicle_id}",
                vehicle_id=vehicle_id,
                camera_id=camera_id, source=source
            )


    async def create_alert(self, session: AsyncSession, type: str, severity: str, message: str, vehicle_id: str = None, camera_id: str = None, source: str = 'real', evidence: dict | None = None):
        from sqlalchemy import select
        conditions = [Alert.type == type,
            Alert.vehicle_id == vehicle_id, Alert.camera_id == camera_id, Alert.source == source,
            Alert.resolved_at.is_(None), Alert.created_at >= datetime.now(timezone.utc) - timedelta(minutes=5)]
        if evidence and evidence.get('plate'):
            conditions.append(Alert.metadata_json['plate'].as_string() == evidence['plate'])
        previous = await session.scalar(select(Alert).where(*conditions).order_by(Alert.created_at.desc()).limit(1))
        if previous:
            return previous
        alert = Alert(
            id=f"alert_{uuid.uuid4().hex[:8]}",
            type=type,
            severity=severity,
            message=message,
            vehicle_id=vehicle_id,
            camera_id=camera_id,
            source=source,
            metadata_json=evidence,
            created_at=datetime.now(timezone.utc)
        )
        session.add(alert)
        await session.commit()
        return alert

alert_engine = AlertEngine()
