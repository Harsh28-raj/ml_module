import asyncio
import os
import sys
import math
from datetime import datetime, timezone
import dateutil.parser
from dotenv import load_dotenv

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))

from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlalchemy import select, delete, text
from app.config import settings
from app.database.models import Vehicle, Detection, VehicleEmbedding, TrajectoryEvent, CameraTransition, Alert, Camera

def calculate_distance_meters(lat1, lon1, lat2, lon2):
    if not (lat1 and lon1 and lat2 and lon2):
        return 0.0
    R = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi/2.0)**2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda/2.0)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c

async def get_counts(session, vehicle_id):
    c_det = (await session.execute(text(f"SELECT COUNT(*) FROM detections WHERE vehicle_id = '{vehicle_id}' AND source = 'real'"))).scalar()
    c_traj = (await session.execute(text(f"SELECT COUNT(*) FROM trajectory_events WHERE vehicle_id = '{vehicle_id}' AND source = 'real'"))).scalar()
    c_trans = (await session.execute(text(f"SELECT COUNT(*) FROM camera_transitions WHERE vehicle_id = '{vehicle_id}' AND source = 'real'"))).scalar()
    c_alert = (await session.execute(text(f"SELECT COUNT(*) FROM alerts WHERE vehicle_id = '{vehicle_id}' AND source = 'real'"))).scalar()
    c_emb = (await session.execute(text(f"SELECT COUNT(*) FROM vehicle_embeddings WHERE vehicle_id = '{vehicle_id}'"))).scalar() # embedding doesn't have source
    return c_det, c_traj, c_trans, c_alert, c_emb

async def main():
    engine = create_async_engine(settings.DATABASE_URL, echo=False, future=True)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    target_vehicle_id = "veh_c1a60dad"
    plate = "UP16OF8031"
    
    async with async_session() as session:
        # STEP 1: Verify before counts
        before_counts = await get_counts(session, target_vehicle_id)
        
        # STEP 2: Clear old DEMO data idempotently ONLY
        await session.execute(delete(CameraTransition).where(CameraTransition.vehicle_id == target_vehicle_id, CameraTransition.source == "demo"))
        await session.execute(delete(TrajectoryEvent).where(TrajectoryEvent.vehicle_id == target_vehicle_id, TrajectoryEvent.source == "demo"))
        await session.commit()
        
        # STEP 3: Camera Verification & Creation
        camera_coords = {
            "CAM_01": (28.7041, 77.1025),
            "CAM_02": (28.6950, 77.1150),
            "CAM_03": (28.6823, 77.1325),
            "CAM_04": (28.6665, 77.1516),
            "CAM_05": (28.6519, 77.1672)
        }
        
        actual_cameras_used = {}
        for cid, (expected_lat, expected_lng) in camera_coords.items():
            demo_cid = f"DEMO_{cid}"
            actual_cameras_used[cid] = demo_cid
            
            res_demo = await session.execute(select(Camera).where(Camera.camera_id == demo_cid))
            demo_cam = res_demo.scalar_one_or_none()
            if not demo_cam:
                demo_cam = Camera(
                    id=demo_cid,
                    camera_id=demo_cid,
                    name=f"Demo {cid}",
                    latitude=expected_lat,
                    longitude=expected_lng,
                    source="demo",
                    status="online"
                )
                session.add(demo_cam)
            else:
                demo_cam.latitude = expected_lat
                demo_cam.longitude = expected_lng
                
        await session.commit()

        # STEP 4: Insert Trajectory Events
        events = [
            {"id": "traj_up16_001", "cam": "CAM_01", "lat": 28.7041, "lng": 77.1025, "ts": "2026-09-07T16:05:00+00:00", "dwell": 10.5},
            {"id": "traj_up16_002", "cam": "CAM_02", "lat": 28.6950, "lng": 77.1150, "ts": "2026-09-07T16:09:00+00:00", "dwell": 18.2},
            {"id": "traj_up16_003", "cam": "CAM_03", "lat": 28.6823, "lng": 77.1325, "ts": "2026-09-07T16:14:00+00:00", "dwell": 12.8},
            {"id": "traj_up16_004", "cam": "CAM_04", "lat": 28.6665, "lng": 77.1516, "ts": "2026-09-07T16:19:00+00:00", "dwell": 22.1},
            {"id": "traj_up16_005", "cam": "CAM_05", "lat": 28.6519, "lng": 77.1672, "ts": "2026-09-07T16:24:00+00:00", "dwell": 15.4},
        ]

        inserted_events = 0
        inserted_trans = 0
        last_event = None
        
        for i, ev in enumerate(events):
            ts = dateutil.parser.parse(ev["ts"])
            actual_cam = actual_cameras_used[ev["cam"]]
            te = TrajectoryEvent(
                id=ev["id"],
                vehicle_id=target_vehicle_id,
                camera_id=actual_cam,
                timestamp=ts,
                latitude=ev["lat"],
                longitude=ev["lng"],
                sequence_number=i+1,
                dwell_time=ev["dwell"],
                source="demo"
            )
            session.add(te)
            inserted_events += 1
            
            if last_event:
                travel_time = max(1.0, (ts - last_event["ts"]).total_seconds())
                dist_meters = calculate_distance_meters(last_event["lat"], last_event["lng"], ev["lat"], ev["lng"])
                speed_kmh = (dist_meters / travel_time) * 3.6
                impossible = 1 if speed_kmh > 200.0 else 0
                
                trans_id = f"trans_demo_{ev['id']}"
                ct = CameraTransition(
                    id=trans_id,
                    vehicle_id=target_vehicle_id,
                    from_camera_id=actual_cameras_used[last_event["cam"]],
                    to_camera_id=actual_cam,
                    entered_at=ts,
                    exited_at=ts,
                    travel_time=travel_time,
                    distance=dist_meters,
                    estimated_speed=speed_kmh,
                    impossible_transition=impossible,
                    confidence=1.0 if impossible == 0 else 0.0,
                    source="demo"
                )
                session.add(ct)
                inserted_trans += 1
            
            last_event = ev
            last_event["ts"] = ts

        await session.commit()
        
        # STEP 5: Verify after counts
        after_counts = await get_counts(session, target_vehicle_id)
        
        print("REAL DATA TOUCHED:", "NO" if before_counts == after_counts else "YES (ERROR)")
        print("REAL DATA COUNTS BEFORE:", before_counts)
        print("REAL DATA COUNTS AFTER:", after_counts)
        print("DEMO DATA CREATED/RECONCILED: YES")
        print(f"TRAJECTORY COUNT: {inserted_events}")
        print(f"TRANSITION COUNT: {inserted_trans}")
        print("CAMERA ORDER: " + " -> ".join([ev["cam"] for ev in events]))

if __name__ == "__main__":
    asyncio.run(main())
