import os
import sys
import asyncio
import uuid
import random
from datetime import datetime, timezone, timedelta
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import delete, func, text

import app.main # Ensures DB and settings are loaded
from app.database.database import async_session_maker
from app.database.models import Camera, Vehicle, Detection, TrajectoryEvent, CameraTransition, Alert

from app.config import settings

DEMO_CAMERAS = [
    {"id": "DEMO_CAM_01", "name": "Hazratganj Crossing", "lat": 26.850000, "lng": 80.949999},
    {"id": "DEMO_CAM_02", "name": "Charbagh Station", "lat": 26.833333, "lng": 80.916666},
    {"id": "DEMO_CAM_03", "name": "Gomti Nagar", "lat": 26.866667, "lng": 81.000000},
    {"id": "DEMO_CAM_04", "name": "Aminabad Market", "lat": 26.841667, "lng": 80.933333},
    {"id": "DEMO_CAM_05", "name": "Alambagh Bus Stand", "lat": 26.816667, "lng": 80.900000},
    {"id": "DEMO_CAM_06", "name": "Indira Nagar", "lat": 26.883333, "lng": 80.983333},
    {"id": "DEMO_CAM_07", "name": "Mahanagar", "lat": 26.875000, "lng": 80.950000},
    {"id": "DEMO_CAM_08", "name": "Airport Road", "lat": 26.766667, "lng": 80.883333},
]

VEHICLE_TYPES = ["car", "motorcycle", "bus", "truck"]
PLATE_PREFIXES = ["UP32", "UP14", "DL01", "MH12", "HR26"]

def generate_plate():
    prefix = random.choice(PLATE_PREFIXES)
    chars = "".join(random.choices("ABCDEFGHIJKLMNOPQRSTUVWXYZ", k=2))
    nums = "".join(random.choices("0123456789", k=4))
    return f"{prefix}{chars}{nums}"

def generate_noisy_plate(actual_plate):
    swaps = {'B': '8', '8': 'B', 'D': '0', '0': 'D', 'Z': '2', '2': 'Z', 'I': '1', '1': 'I'}
    noisy = list(actual_plate)
    idx = random.randint(0, len(noisy)-1)
    if noisy[idx] in swaps:
        noisy[idx] = swaps[noisy[idx]]
    else:
        noisy[idx] = random.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
    return "".join(noisy)

async def clear_demo_data():
    print("Clearing demo data...")
    async with async_session_maker() as session:
        # Delete Alerts
        await session.execute(delete(Alert).where(Alert.source == 'demo'))
        # Delete Transitions
        await session.execute(delete(CameraTransition).where(CameraTransition.source == 'demo'))
        # Delete TrajectoryEvents
        await session.execute(delete(TrajectoryEvent).where(TrajectoryEvent.source == 'demo'))
        # Delete Embeddings
        await session.execute(text("DELETE FROM vehicle_embeddings WHERE vehicle_id IN (SELECT id FROM vehicles WHERE source = 'demo')"))
        # Delete Detections
        await session.execute(delete(Detection).where(Detection.source == 'demo'))
        # Delete Vehicles
        await session.execute(delete(Vehicle).where(Vehicle.source == 'demo'))
        # Delete Cameras
        await session.execute(delete(Camera).where(Camera.source == 'demo'))
        
        await session.commit()
    print("Demo data cleared.")

async def seed_demo_data():
    print("Seeding demo data...")
    async with async_session_maker() as session:
        # 1. Seed Cameras
        for c in DEMO_CAMERAS:
            cam = await session.scalar(select(Camera).where(Camera.camera_id == c["id"], Camera.source == 'demo'))
            if not cam:
                cam = Camera(
                    id=f"demo_cam_{c['id']}",
                    camera_id=c["id"],
                    name=f"[DEMO] {c['name']}",
                    latitude=c["lat"],
                    longitude=c["lng"],
                    location="Demo Location",
                    status="online",
                    source="demo"
                )
                session.add(cam)
        await session.commit()

        # 2. Seed Vehicles
        num_vehicles = random.randint(50, 100)
        now = datetime.now(timezone.utc)
        
        for i in range(num_vehicles):
            vid = f"demo_veh_{uuid.uuid4().hex[:8]}"
            plate = generate_plate()
            vtype = random.choice(VEHICLE_TYPES)
            
            start_time = now - timedelta(minutes=random.randint(60, 240))
            num_transitions = random.randint(2, 6)
            
            vehicle = Vehicle(
                id=vid,
                plate_number=plate,
                vehicle_type=vtype,
                first_seen_at=start_time,
                last_seen_at=start_time,
                source="demo"
            )
            session.add(vehicle)
            
            current_time = start_time
            prev_cam = None
            
            for seq in range(num_transitions):
                cam_info = random.choice(DEMO_CAMERAS)
                cam_id = cam_info["id"]
                
                impossible = random.random() < 0.1
                if prev_cam and impossible:
                    current_time += timedelta(seconds=random.randint(10, 50))
                else:
                    current_time += timedelta(minutes=random.randint(5, 30))
                
                vehicle.last_seen_at = current_time
                vehicle.last_camera_id = cam_id
                
                track_id = f"demo_trk_{uuid.uuid4().hex[:8]}"
                for d_seq in range(random.randint(3, 5)):
                    det_time = current_time + timedelta(seconds=d_seq)
                    is_noisy = random.random() < 0.2
                    obs_plate = generate_noisy_plate(plate) if is_noisy else plate
                    obs_conf = random.uniform(0.3, 0.8) if is_noisy else random.uniform(0.85, 0.99)
                    
                    detection = Detection(
                        id=f"demo_det_{uuid.uuid4().hex[:8]}",
                        event_id=f"demo_evt_{uuid.uuid4().hex[:8]}",
                        vehicle_id=vid,
                        camera_id=cam_id,
                        track_id=track_id,
                        timestamp=det_time,
                        frame_id=f"frame_{d_seq}",
                        plate_text=obs_plate,
                        plate_confidence=obs_conf,
                        vehicle_type=vtype,
                        detection_confidence=random.uniform(0.8, 0.99),
                        source="demo"
                    )
                    session.add(detection)
                
                traj = TrajectoryEvent(
                    id=f"demo_traj_{uuid.uuid4().hex[:8]}",
                    vehicle_id=vid,
                    camera_id=cam_id,
                    timestamp=current_time,
                    latitude=cam_info["lat"],
                    longitude=cam_info["lng"],
                    sequence_number=seq,
                    source="demo"
                )
                session.add(traj)
                
                if prev_cam:
                    dist_km = random.uniform(2.0, 15.0)
                    hours = (current_time - prev_cam["time"]).total_seconds() / 3600.0
                    speed = dist_km / hours if hours > 0 else 999.0
                    
                    is_impossible_bool = 1 if (speed > 160 or impossible) else 0
                    
                    trans = CameraTransition(
                        id=f"demo_trans_{uuid.uuid4().hex[:8]}",
                        vehicle_id=vid,
                        from_camera_id=prev_cam["id"],
                        to_camera_id=cam_id,
                        entered_at=prev_cam["time"],
                        exited_at=current_time,
                        travel_time=hours * 3600,
                        distance=dist_km,
                        estimated_speed=speed,
                        confidence=0.9,
                        impossible_transition=is_impossible_bool,
                        source="demo"
                    )
                    session.add(trans)
                    
                    if is_impossible_bool:
                        alert = Alert(
                            id=f"demo_alert_{uuid.uuid4().hex[:8]}",
                            vehicle_id=vid,
                            camera_id=cam_id,
                            type="IMPOSSIBLE_TRANSITION",
                            severity="HIGH",
                            message=f"Vehicle {plate} travelled suspiciously fast ({speed:.0f} km/h).",
                            source="demo"
                        )
                        session.add(alert)

                prev_cam = {"id": cam_id, "time": current_time}
                
            if random.random() < 0.05:
                session.add(Alert(
                    id=f"demo_alert_{uuid.uuid4().hex[:8]}",
                    vehicle_id=vid,
                    camera_id=cam_id,
                    type="BLACKLIST",
                    severity="CRITICAL",
                    message=f"Blacklisted vehicle {plate} detected at {cam_id}.",
                    source="demo"
                ))

        await session.commit()
    print("Demo data seeded successfully.")

async def status():
    async with async_session_maker() as session:
        sources = ['real', 'demo']
        print(f"{'Table':<20} | {'Real':<10} | {'Demo':<10}")
        print("-" * 45)
        for table, model in [("Cameras", Camera), ("Vehicles", Vehicle), ("Detections", Detection), 
                             ("Trajectories", TrajectoryEvent), ("Transitions", CameraTransition), ("Alerts", Alert)]:
            r_count = await session.scalar(select(func.count(model.id)).where(model.source == 'real'))
            d_count = await session.scalar(select(func.count(model.id)).where(model.source == 'demo'))
            print(f"{table:<20} | {r_count:<10} | {d_count:<10}")

async def main():
    if len(sys.argv) < 2:
        print("Usage: python manage_demo.py [seed|clear|reset|status]")
        return
        
    command = sys.argv[1].lower()
    if command == "clear":
        await clear_demo_data()
    elif command == "seed":
        await seed_demo_data()
    elif command == "reset":
        await clear_demo_data()
        await seed_demo_data()
    elif command == "status":
        await status()
    else:
        print(f"Unknown command: {command}")

if __name__ == "__main__":
    asyncio.run(main())
