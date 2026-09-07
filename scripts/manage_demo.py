import asyncio
import sys
import os
import uuid
import random
from datetime import datetime, timezone, timedelta

# Ensure app is in path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database.database import async_session_maker
from app.database.models import Detection, Vehicle, VehicleEmbedding, TrajectoryEvent, CameraTransition, Alert
from sqlalchemy import delete
from app.core.event_bus import event_bus
from app.main import on_vehicle_observation

CAMERAS = ["CAM_01", "CAM_02", "CAM_03", "CAM_04", "CAM_05", "CAM_06", "CAM_07", "CAM_08"]
PLATES = ["UP32AB1234", "DL01AA1234", "MH12XY9876", "KA05ZZ9999", "TN09AB1111"]

async def clear_demo_data():
    async with async_session_maker() as session:
        print("Clearing demo data...")
        await session.execute(delete(Alert).where(Alert.source == 'demo'))
        await session.execute(delete(CameraTransition).where(CameraTransition.source == 'demo'))
        await session.execute(delete(TrajectoryEvent).where(TrajectoryEvent.source == 'demo'))
        await session.execute(delete(Detection).where(Detection.source == 'demo'))
        
        from sqlalchemy.future import select
        res = await session.execute(select(Vehicle.id).where(Vehicle.source == 'demo'))
        demo_vehicle_ids = [row[0] for row in res.all()]
        
        if demo_vehicle_ids:
            await session.execute(delete(VehicleEmbedding).where(VehicleEmbedding.vehicle_id.in_(demo_vehicle_ids)))
        
        await session.execute(delete(Vehicle).where(Vehicle.source == 'demo'))
        await session.commit()
        print("Demo data cleared.")

async def seed_demo_data():
    print("Seeding demo data...")
    base_time = datetime.now(timezone.utc) - timedelta(hours=1)
    
    for plate in PLATES:
        num_sightings = random.randint(2, 5)
        selected_cameras = random.sample(CAMERAS, num_sightings)
        
        for i, cam in enumerate(selected_cameras):
            timestamp = base_time + timedelta(minutes=i*5)
            ocr_plate = plate
            confidence = random.uniform(0.7, 0.99)
            if random.random() < 0.1:
                ocr_plate = plate[:-1] + "X"
                confidence = random.uniform(0.3, 0.6)
                
            payload = {
                "event_id": f"evt_demo_{uuid.uuid4().hex[:8]}",
                "schema_version": "1.0",
                "type": "vehicle.finalized",
                "track_id": f"{cam}_track_{random.randint(1000, 9999)}",
                "camera_id": cam,
                "timestamp": timestamp.isoformat(),
                "vehicle": {"type": "car", "confidence": 0.95, "bbox": [100, 100, 300, 300], "color": None, "make": None, "model": None},
                "plate": {
                    "text": ocr_plate,
                    "confidence": confidence,
                    "bbox": [150, 200, 250, 250],
                    "observations": []
                },
                "reid": {"embedding": [], "model_version": "none"},
                "source": "demo"
            }
            
            await on_vehicle_observation(payload)
            print(f"Generated sighting for {plate} at {cam} at {timestamp.time()}")

async def stream_demo_data():
    print("Streaming demo data in real-time...")
    while True:
        await asyncio.sleep(2)
        plate = random.choice(PLATES)
        cam = random.choice(CAMERAS)
        payload = {
            "event_id": f"evt_demo_{uuid.uuid4().hex[:8]}",
            "schema_version": "1.0",
            "type": "vehicle.finalized",
            "track_id": f"{cam}_track_{random.randint(1000, 9999)}",
            "camera_id": cam,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "vehicle": {"type": "car", "confidence": 0.95, "bbox": [100, 100, 300, 300], "color": None, "make": None, "model": None},
            "plate": {
                "text": plate,
                "confidence": 0.9,
                "bbox": [150, 200, 250, 250],
                "observations": []
            },
            "reid": {"embedding": [], "model_version": "none"},
            "source": "demo"
        }
        await on_vehicle_observation(payload)
        print(f"Streamed sighting for {plate} at {cam}")

async def main():
    if len(sys.argv) < 2:
        print("Usage: python manage_demo.py [seed|clear|reset|stream]")
        return
        
    cmd = sys.argv[1]
    if cmd == "clear":
        await clear_demo_data()
    elif cmd == "seed":
        await seed_demo_data()
    elif cmd == "reset":
        await clear_demo_data()
        await seed_demo_data()
    elif cmd == "stream":
        await stream_demo_data()
    else:
        print("Unknown command")

if __name__ == "__main__":
    asyncio.run(main())
