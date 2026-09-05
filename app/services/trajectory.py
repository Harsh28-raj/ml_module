from typing import Dict, Any, List
from datetime import datetime, timezone
import dateutil.parser
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import desc
from app.database.models import TrajectoryEvent, CameraTransition
import uuid

class TrajectoryEngine:
    async def update_trajectory(self, session: AsyncSession, vehicle_id: str, detection: Dict[str, Any]):
        """
        Record a vehicle's appearance at a camera and compute transitions.
        """
        camera_id = detection.get('camera_id')
        timestamp_str = detection.get('timestamp')
        timestamp = dateutil.parser.parse(timestamp_str) if timestamp_str else datetime.now(timezone.utc)
        
        # Get last trajectory event for this vehicle
        result = await session.execute(
            select(TrajectoryEvent)
            .where(TrajectoryEvent.vehicle_id == vehicle_id)
            .order_by(desc(TrajectoryEvent.sequence_number))
            .limit(1)
        )
        last_event = result.scalar_one_or_none()
        
        # Check if still at the same camera
        if last_event and last_event.camera_id == camera_id:
            # Update dwell time
            dwell = (timestamp - last_event.timestamp).total_seconds()
            last_event.dwell_time = dwell
            await session.commit()
            return None # No transition yet
            
        # New camera or first sighting
        new_sequence = (last_event.sequence_number + 1) if last_event else 1
        new_event = TrajectoryEvent(
            id=f"traj_{uuid.uuid4().hex[:8]}",
            vehicle_id=vehicle_id,
            camera_id=camera_id,
            timestamp=timestamp,
            sequence_number=new_sequence,
            dwell_time=0.0
        )
        session.add(new_event)
        
        transition = None
        if last_event:
            transition = CameraTransition(
                id=f"trans_{uuid.uuid4().hex[:8]}",
                vehicle_id=vehicle_id,
                from_camera_id=last_event.camera_id,
                to_camera_id=camera_id,
                entered_at=timestamp,
                confidence=1.0
            )
            session.add(transition)
            
        await session.commit()
        return transition

trajectory_engine = TrajectoryEngine()
