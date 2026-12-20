from typing import Dict, Any, List
from datetime import datetime, timezone
import dateutil.parser
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import desc
from app.database.models import TrajectoryEvent, CameraTransition, Camera
from app.services.camera_metadata import get_camera_coordinates
import uuid
import math

def calculate_distance_meters(lat1, lon1, lat2, lon2):
    """Haversine formula to calculate approximate distance in meters."""
    if any(value is None for value in (lat1, lon1, lat2, lon2)):
        return 0.0
    R = 6371000.0  # Earth radius in meters
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi/2.0)**2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda/2.0)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c

class TrajectoryEngine:
    async def update_trajectory(self, session: AsyncSession, vehicle_id: str, detection: Dict[str, Any]):
        """
        Record a vehicle's appearance at a camera and compute transitions with GPS coordinates.
        """
        camera_id = detection.get('camera_id')
        timestamp_str = detection.get('timestamp')
        timestamp = dateutil.parser.parse(timestamp_str) if timestamp_str else datetime.now(timezone.utc)
        
        coords = get_camera_coordinates(camera_id)
        camera_result = await session.execute(select(Camera).where(Camera.camera_id == camera_id))
        camera = camera_result.scalar_one_or_none()
        lat = camera.latitude if camera else (coords.get('lat') if coords else None)
        lng = camera.longitude if camera else (coords.get('lng') if coords else None)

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
            last_event.dwell_time = max(0.0, dwell)
            await session.commit()
            return None # No transition yet
            
        # New camera or first sighting
        new_sequence = (last_event.sequence_number + 1) if last_event else 1
        new_event = TrajectoryEvent(
            id=f"traj_{uuid.uuid4().hex[:8]}",
            vehicle_id=vehicle_id,
            camera_id=camera_id,
            latitude=lat,
            longitude=lng,
            timestamp=timestamp,
            sequence_number=new_sequence,
            dwell_time=0.0,
            source=detection.get('source', 'real')
        )
        session.add(new_event)
        
        transition = None
        if last_event:
            travel_time = max(1.0, (timestamp - last_event.timestamp).total_seconds())
            dist_meters = calculate_distance_meters(last_event.latitude, last_event.longitude, lat, lng)
            speed_kmh = (dist_meters / travel_time) * 3.6 if dist_meters > 0 else 0.0

            # SIH Constraint: Flag physically impossible transitions (e.g., > 200 km/h in city)
            impossible = 1 if speed_kmh > 200.0 else 0

            transition = CameraTransition(
                id=f"trans_{uuid.uuid4().hex[:8]}",
                vehicle_id=vehicle_id,
                from_camera_id=last_event.camera_id,
                to_camera_id=camera_id,
                entered_at=timestamp,
                travel_time=travel_time,
                distance=dist_meters,
                estimated_speed=speed_kmh,
                impossible_transition=impossible,
                confidence=1.0 if impossible == 0 else 0.0,
                source=detection.get('source', 'real')
            )
            session.add(transition)
            
            # Optionally emit an alert event if impossible
            if impossible:
                from app.services.alerts import alert_engine
                await alert_engine.create_alert(
                    session=session,
                    type="IMPOSSIBLE_TRANSITION",
                    severity="HIGH",
                    message=f"Impossible transition detected: {speed_kmh:.1f} km/h between {last_event.camera_id} and {camera_id}",
                    vehicle_id=vehicle_id,
                    camera_id=camera_id
                )
            
        await session.commit()
        return transition

trajectory_engine = TrajectoryEngine()

