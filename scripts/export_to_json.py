import asyncio
import json
import os
from datetime import datetime
from sqlalchemy.future import select
from sqlalchemy.ext.asyncio import AsyncSession

import sys
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database.database import async_session_maker
from app.database.models import Camera, Vehicle, Detection, TrajectoryEvent, CameraTransition, Alert

# Helper to serialize datetime objects
def custom_serializer(obj):
    if isinstance(obj, datetime):
        return obj.isoformat()
    raise TypeError(f"Type {type(obj)} not serializable")

async def export_data():
    print("Exporting database to JSON for frontend...")
    
    export_dict = {
        "cameras": [],
        "vehicles": [],
        "detections": [],
        "trajectory_events": [],
        "camera_transitions": [],
        "alerts": []
    }
    
    async with async_session_maker() as session:
        # Export Cameras
        res = await session.execute(select(Camera))
        for c in res.scalars().all():
            export_dict["cameras"].append({
                "id": c.id,
                "camera_id": c.camera_id,
                "name": c.name,
                "latitude": c.latitude,
                "longitude": c.longitude,
                "location": c.location,
                "status": c.status,
                "source": c.source
            })
            
        # Export Vehicles
        res = await session.execute(select(Vehicle))
        for v in res.scalars().all():
            export_dict["vehicles"].append({
                "id": v.id,
                "plate_number": v.plate_number,
                "vehicle_type": v.vehicle_type,
                "first_seen_at": v.first_seen_at,
                "last_seen_at": v.last_seen_at,
                "last_camera_id": v.last_camera_id,
                "source": v.source
            })
            
        # Export Detections
        res = await session.execute(select(Detection).limit(1000)) # Limit to prevent massive file
        for d in res.scalars().all():
            export_dict["detections"].append({
                "id": d.id,
                "vehicle_id": d.vehicle_id,
                "camera_id": d.camera_id,
                "timestamp": d.timestamp,
                "plate_text": d.plate_text,
                "plate_confidence": d.plate_confidence,
                "source": d.source
            })
            
        # Export Alerts
        res = await session.execute(select(Alert))
        for a in res.scalars().all():
            export_dict["alerts"].append({
                "id": a.id,
                "vehicle_id": a.vehicle_id,
                "camera_id": a.camera_id,
                "type": a.type,
                "severity": a.severity,
                "message": a.message,
                "timestamp": a.created_at,
                "source": a.source
            })
            
        # Export Trajectory
        res = await session.execute(select(TrajectoryEvent).limit(1000))
        for t in res.scalars().all():
            export_dict["trajectory_events"].append({
                "id": t.id,
                "vehicle_id": t.vehicle_id,
                "camera_id": t.camera_id,
                "timestamp": t.timestamp,
                "sequence_number": t.sequence_number,
                "source": t.source
            })
            
    output_file = "frontend_mock_data.json"
    with open(output_file, "w") as f:
        json.dump(export_dict, f, default=custom_serializer, indent=2)
        
    print(f"✅ Data exported successfully to {output_file}")
    print(f"Cameras: {len(export_dict['cameras'])}")
    print(f"Vehicles: {len(export_dict['vehicles'])}")
    print(f"Detections: {len(export_dict['detections'])}")
    print(f"Alerts: {len(export_dict['alerts'])}")
    print(f"Trajectory Events: {len(export_dict['trajectory_events'])}")

if __name__ == "__main__":
    asyncio.run(export_data())
