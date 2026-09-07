import asyncio
import os
import sys
import json
from datetime import datetime

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database.database import async_session_maker
from app.database.models import Vehicle, TrajectoryEvent
from app.services.camera_metadata import get_camera_coordinates
from sqlalchemy.future import select

class DateTimeEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, datetime):
            return obj.isoformat()
        return super().default(obj)

async def test_responses():
    async with async_session_maker() as db:
        print("\n\n=== GET /api/v1/vehicles/{vehicle_id}/trajectory (Real Data) ===")
        # Get the specific vehicle
        v_res = await db.execute(select(Vehicle).where(Vehicle.id=="veh_c1a60dad").limit(1))
        vehicle = v_res.scalar_one_or_none()
        
        if not vehicle:
            print("No real vehicles found.")
            return

        print(f"Testing Trajectory for Vehicle ID: {vehicle.id} (Plate: {vehicle.plate_number})")

        # Fetch trajectory events
        result = await db.execute(
            select(TrajectoryEvent)
            .where(TrajectoryEvent.vehicle_id == vehicle.id)
            .order_by(TrajectoryEvent.sequence_number.asc())
        )
        events = result.scalars().all()

        points = []
        coordinates = []
        
        for ev in events:
            lat = ev.latitude
            lng = ev.longitude
            if not lat or not lng:
                coords = get_camera_coordinates(ev.camera_id)
                lat = coords.get("lat", 0.0)
                lng = coords.get("lng", 0.0)

            point_data = {
                "id": ev.id,
                "vehicle_id": vehicle.id,
                "plate_number": vehicle.plate_number,
                "sequence": ev.sequence_number,
                "camera_id": ev.camera_id,
                "latitude": lat,
                "longitude": lng,
                "timestamp": ev.timestamp.isoformat() if ev.timestamp else None,
                "dwell_time": ev.dwell_time or 0.0
            }
            points.append(point_data)
            
            if lat and lng and (lat != 0.0 or lng != 0.0):
                coordinates.append([lng, lat])

        geojson_linestring = {
            "type": "Feature",
            "geometry": {
                "type": "LineString",
                "coordinates": coordinates
            },
            "properties": {
                "vehicle_id": vehicle.id,
                "plate_number": vehicle.plate_number,
                "vehicle_type": vehicle.vehicle_type,
                "total_waypoints": len(points)
            }
        }

        response = {
            "vehicle_id": vehicle.id,
            "plate_number": vehicle.plate_number,
            "vehicle_type": vehicle.vehicle_type,
            "total_sightings": len(points),
            "trajectory": points,
            "geojson": geojson_linestring
        }

        print(json.dumps(response, cls=DateTimeEncoder, indent=2))

if __name__ == "__main__":
    asyncio.run(test_responses())
