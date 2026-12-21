import asyncio
import sys
import os
import random
from datetime import datetime, timedelta, timezone
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlalchemy import delete, select
import math

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from app.config import settings
from app.database.models import (
    Camera, Vehicle, Detection, TrajectoryEvent, CameraTransition, Alert
)

engine = create_async_engine(settings.DATABASE_URL, echo=False, future=True)
async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

CAMERAS_DATA = [
    {"camera_id": "CAM_01", "name": "Rohini Sector 7", "lat": 28.7041, "lng": 77.1025},
    {"camera_id": "CAM_02", "name": "Pitampura", "lat": 28.6950, "lng": 77.1150},
    {"camera_id": "CAM_03", "name": "Shalimar Bagh", "lat": 28.6823, "lng": 77.1325},
    {"camera_id": "CAM_04", "name": "Ashok Vihar", "lat": 28.6665, "lng": 77.1516},
    {"camera_id": "CAM_05", "name": "ISBT Kashmere Gate", "lat": 28.6519, "lng": 77.1672},
    {"camera_id": "CAM_06", "name": "Shahdara", "lat": 28.6650, "lng": 77.1810},
    {"camera_id": "CAM_07", "name": "Seelampur", "lat": 28.6810, "lng": 77.1700},
    {"camera_id": "CAM_08", "name": "Jahangirpuri", "lat": 28.6970, "lng": 77.1550},
]

INDIAN_PLATES = [
    "DL01AB1234", "DL03CD4521", "UP32XY7812", "HR26MN4421", "DL07PQ9182", 
    "UP14KL5520", "HR12AB7319", "DL05ZX2847", "UP16RT6402", "DL02CD5678",
    "DL03EF9012", "UP16GH3456", "UP32JK7890", "HR26LM1234", "HR12NP5678",
    "MH01AB1234", "KA05JK5678", "TS09CD9012", "GJ01XY3456", "RJ14PQ7890",
    "PB02AB1111", "CH01CD2222", "UK07EF3333", "MP04GH4444", "TN09JK5555",
    "KL01LM6666", "AP09NP7777", "WB02QR8888", "OD02ST9999", "JH01UV0000",
    "CG04WX1111", "BR01YZ2222", "AS01AB3333", "HP03CD4444", "JK02EF5555",
    "TR01GH6666", "ML05JK7777", "NL01LM8888", "MZ01NP9999", "SK01QR0000",
    "GA01ST1111", "PY01UV2222", "AN01WX3333", "CH02YZ4444", "DD03AB5555",
    "DN09CD6666", "LD01EF7777", "MH02GH8888", "KA01JK9999"
]

VEHICLE_TYPES = ["car", "motorcycle", "truck", "bus"]
VEHICLE_WEIGHTS = [0.60, 0.20, 0.10, 0.10]
COLORS = ["white", "black", "silver", "grey", "red", "blue", "brown"]

def haversine_distance(lat1, lon1, lat2, lon2):
    R = 6371.0
    lat1_rad, lon1_rad = math.radians(lat1), math.radians(lon1)
    lat2_rad, lon2_rad = math.radians(lat2), math.radians(lon2)
    dlat = lat2_rad - lat1_rad
    dlon = lon2_rad - lon1_rad
    a = math.sin(dlat / 2)**2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlon / 2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c

async def clear_demo_data(session):
    print("Clearing existing demo data...")
    # Delete in dependency order
    await session.execute(delete(Alert).where(Alert.source == 'demo'))
    await session.execute(delete(CameraTransition).where(CameraTransition.source == 'demo'))
    await session.execute(delete(TrajectoryEvent).where(TrajectoryEvent.source == 'demo'))
    await session.execute(delete(Detection).where(Detection.source == 'demo'))
    await session.execute(delete(Vehicle).where(Vehicle.source == 'demo'))
    await session.execute(delete(Camera).where(Camera.source == 'demo'))
    await session.commit()
    print("Demo data cleared.")

async def seed_demo_data(session):
    print("Seeding demo data...")
    now = datetime.now(timezone.utc)
    
    # 1. Cameras
    for c in CAMERAS_DATA:
        res = await session.execute(select(Camera).where(Camera.camera_id == c["camera_id"]))
        existing_cam = res.scalar_one_or_none()
        
        if existing_cam:
            existing_cam.latitude = c["lat"]
            existing_cam.longitude = c["lng"]
            existing_cam.name = c["name"]
            existing_cam.location = "Delhi"
            # we do not change its source
        else:
            cam = Camera(
                id=c["camera_id"],
                camera_id=c["camera_id"],
                name=c["name"],
                latitude=c["lat"],
                longitude=c["lng"],
                location="Delhi",
                status="online",
                source="demo"
            )
            session.add(cam)
            
    await session.commit()

    # 2. Vehicles
    random.seed(42)  # Deterministic
    
    vehicles_data = []
    
    # Target Special Vehicle
    veh_target = Vehicle(
        id="veh_demo_up16of8031",
        plate_number="UP16OF8031",
        vehicle_type="car",
        color="white",
        make="Hyundai",
        model="Creta",
        status="active",
        source="demo",
        first_seen_at=now - timedelta(days=1),
        last_seen_at=now
    )
    vehicles_data.append(veh_target)
    
    VEHICLE_BRANDS = {
        "car": [("Maruti Suzuki", "Swift"), ("Hyundai", "Creta"), ("Honda", "City"), ("Tata", "Nexon"), ("Mahindra", "XUV700"), ("Toyota", "Fortuner")],
        "motorcycle": [("Royal Enfield", "Classic 350"), ("Bajaj", "Pulsar 150"), ("TVS", "Apache RTR"), ("Honda", "Activa 6G")],
        "truck": [("Tata Motors", "Prima"), ("Ashok Leyland", "Dost"), ("Eicher", "Pro 2049")],
        "bus": [("Volvo", "9400"), ("Tata Motors", "Marcopolo"), ("Ashok Leyland", "Sunshine")]
    }

    for i, plate in enumerate(INDIAN_PLATES[:49]):
        vtype = random.choices(VEHICLE_TYPES, VEHICLE_WEIGHTS)[0]
        vcolor = random.choice(COLORS)
        vmake, vmodel = random.choice(VEHICLE_BRANDS[vtype])
        
        veh = Vehicle(
            id=f"veh_demo_{str(i+1).zfill(3)}",
            plate_number=plate,
            vehicle_type=vtype,
            color=vcolor,
            make=vmake,
            model=vmodel,
            status="active",
            source="demo",
            first_seen_at=now - timedelta(days=random.randint(1, 5)),
            last_seen_at=now
        )
        vehicles_data.append(veh)

    session.add_all(vehicles_data)
    await session.commit()

    # 3. Special Trajectory for UP16OF8031: yesterday's evening run, 16:05 IST
    # (10:35 UTC), so it stays recent whenever the demo is reset.
    journey_start = (now - timedelta(days=1)).replace(hour=10, minute=35, second=0, microsecond=0)
    target_route = [
        {"cam": "CAM_01", "lat": 28.7041, "lng": 77.1025, "minutes": 0, "dwell": 10.5},
        {"cam": "CAM_02", "lat": 28.6950, "lng": 77.1150, "minutes": 4, "dwell": 18.2},
        {"cam": "CAM_03", "lat": 28.6823, "lng": 77.1325, "minutes": 9, "dwell": 12.8},
        {"cam": "CAM_04", "lat": 28.6665, "lng": 77.1516, "minutes": 14, "dwell": 22.1},
        {"cam": "CAM_05", "lat": 28.6519, "lng": 77.1672, "minutes": 19, "dwell": 15.4},
    ]
    for step in target_route:
        step["ts"] = journey_start + timedelta(minutes=step["minutes"])
    veh_target.first_seen_at = target_route[0]["ts"]
    veh_target.last_seen_at = target_route[-1]["ts"]
    veh_target.last_camera_id = target_route[-1]["cam"]

    for i, step in enumerate(target_route):
        ts = step["ts"]
        
        # Add 1 Detection per trajectory point
        det = Detection(
            id=f"det_demo_up16_{i+1}",
            event_id=f"evt_demo_up16_{i+1}",
            vehicle_id="veh_demo_up16of8031",
            camera_id=step["cam"],
            track_id=f"track_{step['cam']}_{random.randint(100, 999)}",
            timestamp=ts,
            frame_id=f"frame_{i*30}",
            plate_text="UP16OF8031" if i != 2 else "UP16OF803I", # Realistic OCR noise
            plate_confidence=0.96 if i != 2 else 0.71,
            vehicle_type="car",
            vehicle_color="white",
            detection_confidence=0.95,
            source="demo",
            bbox={"x": 100, "y": 100, "w": 50, "h": 20}
        )
        session.add(det)
        
        traj = TrajectoryEvent(
            id=f"traj_up16_{str(i+1).zfill(3)}",
            vehicle_id="veh_demo_up16of8031",
            camera_id=step["cam"],
            timestamp=ts,
            latitude=step["lat"],
            longitude=step["lng"],
            sequence_number=i+1,
            dwell_time=step["dwell"],
            source="demo"
        )
        session.add(traj)
        
        if i > 0:
            prev_step = target_route[i-1]
            prev_ts = prev_step["ts"]
            dist = haversine_distance(prev_step["lat"], prev_step["lng"], step["lat"], step["lng"])
            travel_time_hours = (ts - prev_ts).total_seconds() / 3600.0
            speed = dist / travel_time_hours if travel_time_hours > 0 else 0
            
            trans = CameraTransition(
                id=f"trans_up16_{i}",
                vehicle_id="veh_demo_up16of8031",
                from_camera_id=prev_step["cam"],
                to_camera_id=step["cam"],
                entered_at=prev_ts,
                exited_at=ts,
                travel_time=travel_time_hours * 3600,
                distance=dist,
                estimated_speed=speed,
                confidence=0.9,
                impossible_transition=1 if speed > 160 else 0,
                source="demo"
            )
            session.add(trans)

    # 4. Generate Routes for other 49 vehicles
    routes = [
        ["CAM_01", "CAM_02", "CAM_03", "CAM_04"],
        ["CAM_02", "CAM_05", "CAM_06"],
        ["CAM_03", "CAM_04", "CAM_07", "CAM_08"],
        ["CAM_08", "CAM_07", "CAM_05", "CAM_02"],
        ["CAM_06", "CAM_07", "CAM_08", "CAM_04", "CAM_03", "CAM_02"],
        ["CAM_01", "CAM_08"]
    ]

    det_counter = 0
    traj_counter = 0
    trans_counter = 0
    alert_counter = 0
    
    for i, veh in enumerate(vehicles_data[1:]): # skip the special one
        route = random.choice(routes)
        if i % 3 == 0:
            route = route[:2] # make some shorter
            
        base_ts = now - timedelta(hours=random.randint(2, 48))
        
        prev_cam = None
        prev_lat = None
        prev_lng = None
        prev_ts = None
        
        for seq, cam_id in enumerate(route):
            cam_info = next(c for c in CAMERAS_DATA if c["camera_id"] == cam_id)
            lat, lng = cam_info["lat"], cam_info["lng"]
            
            ts = base_ts + timedelta(minutes=seq*random.randint(5, 15))
            
            # Impossible transition injection (10% chance)
            is_impossible = False
            if seq > 0 and random.random() < 0.10:
                ts = prev_ts + timedelta(seconds=10) # 10 seconds for a few km = impossible
                is_impossible = True
                
            det_counter += 1
            ocr_text = veh.plate_number
            ocr_conf = random.uniform(0.70, 0.99)
            if random.random() < 0.15:
                ocr_text = ocr_text[:-1] + random.choice(["I", "0", "8", "B", "Z"])
                ocr_conf = random.uniform(0.45, 0.69)
                
                # LOW OCR ALERT
                # Severities follow app/services/alerts.py and trajectory.py.
                alert = Alert(
                    id=f"alert_demo_{alert_counter}",
                    vehicle_id=veh.id,
                    camera_id=cam_id,
                    type="LOW_OCR_CONFIDENCE",
                    severity="LOW" if ocr_conf >= 0.5 else "MEDIUM",
                    message=f"Low OCR confidence ({ocr_conf:.2f}) for plate {ocr_text}",
                    source="demo",
                    created_at=ts,
                )
                session.add(alert)
                alert_counter += 1

            det = Detection(
                id=f"det_demo_{str(det_counter).zfill(4)}",
                event_id=f"evt_demo_{str(det_counter).zfill(4)}",
                vehicle_id=veh.id,
                camera_id=cam_id,
                track_id=f"track_{cam_id}_{random.randint(100, 999)}",
                timestamp=ts,
                frame_id=f"frame_{seq*30}",
                plate_text=ocr_text,
                plate_confidence=ocr_conf,
                vehicle_type=veh.vehicle_type,
                vehicle_color=veh.color,
                detection_confidence=random.uniform(0.70, 0.99),
                source="demo",
                bbox={"x": random.randint(10, 200), "y": random.randint(10, 200), "w": 50, "h": 20}
            )
            session.add(det)
            
            traj_counter += 1
            traj = TrajectoryEvent(
                id=f"traj_demo_{str(traj_counter).zfill(4)}",
                vehicle_id=veh.id,
                camera_id=cam_id,
                timestamp=ts,
                latitude=lat,
                longitude=lng,
                sequence_number=seq+1,
                dwell_time=random.uniform(5.0, 30.0),
                source="demo"
            )
            session.add(traj)
            
            if seq > 0:
                trans_counter += 1
                dist = haversine_distance(prev_lat, prev_lng, lat, lng)
                travel_time_hours = (ts - prev_ts).total_seconds() / 3600.0
                speed = dist / travel_time_hours if travel_time_hours > 0 else 0
                
                trans = CameraTransition(
                    id=f"trans_demo_{str(trans_counter).zfill(4)}",
                    vehicle_id=veh.id,
                    from_camera_id=prev_cam,
                    to_camera_id=cam_id,
                    entered_at=prev_ts,
                    exited_at=ts,
                    travel_time=travel_time_hours * 3600,
                    distance=dist,
                    estimated_speed=speed,
                    confidence=random.uniform(0.7, 0.99),
                    impossible_transition=1 if (speed > 160 or is_impossible) else 0,
                    source="demo"
                )
                session.add(trans)
                
                if trans.impossible_transition == 1:
                    alert = Alert(
                        id=f"alert_demo_{alert_counter}",
                        vehicle_id=veh.id,
                        camera_id=cam_id,
                        type="IMPOSSIBLE_TRANSITION",
                        severity="HIGH",
                        message=f"Impossible transition detected: {speed:.1f} km/h between {prev_cam} and {cam_id}",
                        metadata_json={"from_camera": prev_cam, "to_camera": cam_id, "speed": speed, "distance": dist},
                        source="demo",
                        created_at=ts,
                    )
                    session.add(alert)
                    alert_counter += 1

            prev_cam, prev_lat, prev_lng, prev_ts = cam_id, lat, lng, ts
            veh.first_seen_at = min(veh.first_seen_at, ts)
            veh.last_seen_at, veh.last_camera_id = ts, cam_id

    # Watchlist matches are seeded by seed_demo_extras.py with the watchlist.
    await session.commit()
    print(f"Demo data seeded. Vehicles: {len(vehicles_data)}, Detections: {det_counter+5}, Trajectories: {traj_counter+5}")

async def main():
    if len(sys.argv) < 2:
        print("Usage: python manage_demo.py [seed|clear|reset]")
        return
        
    cmd = sys.argv[1]
    async with async_session() as session:
        if cmd == "clear":
            await clear_demo_data(session)
        elif cmd == "seed":
            await seed_demo_data(session)
        elif cmd == "reset":
            await clear_demo_data(session)
            await seed_demo_data(session)
        else:
            print(f"Unknown command: {cmd}")

if __name__ == "__main__":
    asyncio.run(main())
