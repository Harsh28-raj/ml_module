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
from app.database.models import Vehicle, TrajectoryEvent, CameraTransition, Camera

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

PAYLOAD = [
  {
    "vehicle_id": "veh_dl01xy9999",
    "plate_number": "DL01XY9999",
    "vehicle_type": "car",
    "trajectory": [
      {"id":"traj_dl01_001","sequence":1,"camera_id":"CAM_01","latitude":26.8792,"longitude":80.9456,"timestamp":"2026-09-08T09:00:00+00:00","dwell_time":22.4},
      {"id":"traj_dl01_002","sequence":2,"camera_id":"CAM_02","latitude":26.871,"longitude":80.9334,"timestamp":"2026-09-08T09:06:00+00:00","dwell_time":15.8},
      {"id":"traj_dl01_003","sequence":3,"camera_id":"CAM_03","latitude":26.8625,"longitude":80.923,"timestamp":"2026-09-08T09:12:00+00:00","dwell_time":31.2},
      {"id":"traj_dl01_004","sequence":4,"camera_id":"CAM_04","latitude":26.8561,"longitude":80.9163,"timestamp":"2026-09-08T09:18:00+00:00","dwell_time":18.6},
      {"id":"traj_dl01_005","sequence":5,"camera_id":"CAM_05","latitude":26.8468,"longitude":80.9105,"timestamp":"2026-09-08T09:25:00+00:00","dwell_time":25.1}
    ]
  },
  {
    "vehicle_id": "veh_uk07ab1234",
    "plate_number": "UK07AB1234",
    "vehicle_type": "car",
    "trajectory": [
      {"id":"traj_ukab_001","sequence":1,"camera_id":"CAM_01","latitude":26.876,"longitude":80.9748,"timestamp":"2026-09-08T09:10:00+00:00","dwell_time":19.5},
      {"id":"traj_ukab_002","sequence":2,"camera_id":"CAM_02","latitude":26.87,"longitude":80.9635,"timestamp":"2026-09-08T09:16:00+00:00","dwell_time":27.7},
      {"id":"traj_ukab_003","sequence":3,"camera_id":"CAM_03","latitude":26.862,"longitude":80.952,"timestamp":"2026-09-08T09:23:00+00:00","dwell_time":12.9},
      {"id":"traj_ukab_004","sequence":4,"camera_id":"CAM_04","latitude":26.8544,"longitude":80.943,"timestamp":"2026-09-08T09:30:00+00:00","dwell_time":20.3},
      {"id":"traj_ukab_005","sequence":5,"camera_id":"CAM_05","latitude":26.8493,"longitude":80.934,"timestamp":"2026-09-08T09:36:00+00:00","dwell_time":16.4}
    ]
  },
  {
    "vehicle_id": "veh_uk07cd5678",
    "plate_number": "UK07CD5678",
    "vehicle_type": "motorcycle",
    "trajectory": [
      {"id":"traj_ukcd_001","sequence":1,"camera_id":"CAM_01","latitude":26.8527,"longitude":80.9311,"timestamp":"2026-09-08T09:20:00+00:00","dwell_time":11.2},
      {"id":"traj_ukcd_002","sequence":2,"camera_id":"CAM_02","latitude":26.8588,"longitude":80.9418,"timestamp":"2026-09-08T09:25:00+00:00","dwell_time":14.6},
      {"id":"traj_ukcd_003","sequence":3,"camera_id":"CAM_03","latitude":26.8648,"longitude":80.9506,"timestamp":"2026-09-08T09:30:00+00:00","dwell_time":9.8},
      {"id":"traj_ukcd_004","sequence":4,"camera_id":"CAM_04","latitude":26.8705,"longitude":80.9587,"timestamp":"2026-09-08T09:35:00+00:00","dwell_time":17.1},
      {"id":"traj_ukcd_005","sequence":5,"camera_id":"CAM_05","latitude":26.8771,"longitude":80.9675,"timestamp":"2026-09-08T09:40:00+00:00","dwell_time":13.5}
    ]
  },
  {
    "vehicle_id": "veh_up14ef4321",
    "plate_number": "UP14EF4321",
    "vehicle_type": "truck",
    "trajectory": [
      {"id":"traj_up14_001","sequence":1,"camera_id":"CAM_01","latitude":26.821,"longitude":80.946,"timestamp":"2026-09-08T09:30:00+00:00","dwell_time":46.2},
      {"id":"traj_up14_002","sequence":2,"camera_id":"CAM_02","latitude":26.828,"longitude":80.9375,"timestamp":"2026-09-08T09:38:00+00:00","dwell_time":38.7},
      {"id":"traj_up14_003","sequence":3,"camera_id":"CAM_03","latitude":26.8362,"longitude":80.9288,"timestamp":"2026-09-08T09:47:00+00:00","dwell_time":51.4},
      {"id":"traj_up14_004","sequence":4,"camera_id":"CAM_04","latitude":26.8446,"longitude":80.9207,"timestamp":"2026-09-08T09:56:00+00:00","dwell_time":42.1},
      {"id":"traj_up14_005","sequence":5,"camera_id":"CAM_05","latitude":26.8532,"longitude":80.9142,"timestamp":"2026-09-08T10:05:00+00:00","dwell_time":35.6}
    ]
  },
  {
    "vehicle_id": "veh_ch01aa5566",
    "plate_number": "CH01AA5566",
    "vehicle_type": "car",
    "trajectory": [
      {"id":"traj_ch01_001","sequence":1,"camera_id":"CAM_01","latitude":26.844,"longitude":80.878,"timestamp":"2026-09-08T10:00:00+00:00","dwell_time":18.3},
      {"id":"traj_ch01_002","sequence":2,"camera_id":"CAM_02","latitude":26.8475,"longitude":80.8905,"timestamp":"2026-09-08T10:06:00+00:00","dwell_time":24.5},
      {"id":"traj_ch01_003","sequence":3,"camera_id":"CAM_03","latitude":26.8505,"longitude":80.902,"timestamp":"2026-09-08T10:12:00+00:00","dwell_time":16.7},
      {"id":"traj_ch01_004","sequence":4,"camera_id":"CAM_04","latitude":26.8533,"longitude":80.914,"timestamp":"2026-09-08T10:18:00+00:00","dwell_time":29.2},
      {"id":"traj_ch01_005","sequence":5,"camera_id":"CAM_05","latitude":26.856,"longitude":80.9255,"timestamp":"2026-09-08T10:24:00+00:00","dwell_time":21.6}
    ]
  },
  {
    "vehicle_id": "veh_uk07jk3344",
    "plate_number": "UK07JK3344",
    "vehicle_type": "bus",
    "trajectory": [
      {"id":"traj_ukjk_001","sequence":1,"camera_id":"CAM_01","latitude":26.764,"longitude":80.925,"timestamp":"2026-09-08T10:10:00+00:00","dwell_time":55.7},
      {"id":"traj_ukjk_002","sequence":2,"camera_id":"CAM_02","latitude":26.778,"longitude":80.934,"timestamp":"2026-09-08T10:19:00+00:00","dwell_time":61.3},
      {"id":"traj_ukjk_003","sequence":3,"camera_id":"CAM_03","latitude":26.793,"longitude":80.941,"timestamp":"2026-09-08T10:28:00+00:00","dwell_time":48.2},
      {"id":"traj_ukjk_004","sequence":4,"camera_id":"CAM_04","latitude":26.809,"longitude":80.947,"timestamp":"2026-09-08T10:37:00+00:00","dwell_time":59.1},
      {"id":"traj_ukjk_005","sequence":5,"camera_id":"CAM_05","latitude":26.824,"longitude":80.951,"timestamp":"2026-09-08T10:46:00+00:00","dwell_time":52.4}
    ]
  },
  {
    "vehicle_id": "veh_dl1pab1122",
    "plate_number": "DL1PAB1122",
    "vehicle_type": "car",
    "trajectory": [
      {"id":"traj_dlp_001","sequence":1,"camera_id":"CAM_01","latitude":26.901,"longitude":80.932,"timestamp":"2026-09-08T10:20:00+00:00","dwell_time":14.8},
      {"id":"traj_dlp_002","sequence":2,"camera_id":"CAM_02","latitude":26.892,"longitude":80.937,"timestamp":"2026-09-08T10:26:00+00:00","dwell_time":19.7},
      {"id":"traj_dlp_003","sequence":3,"camera_id":"CAM_03","latitude":26.883,"longitude":80.941,"timestamp":"2026-09-08T10:32:00+00:00","dwell_time":17.4},
      {"id":"traj_dlp_004","sequence":4,"camera_id":"CAM_04","latitude":26.874,"longitude":80.946,"timestamp":"2026-09-08T10:38:00+00:00","dwell_time":23.5},
      {"id":"traj_dlp_005","sequence":5,"camera_id":"CAM_05","latitude":26.865,"longitude":80.95,"timestamp":"2026-09-08T10:44:00+00:00","dwell_time":20.2}
    ]
  },
  {
    "vehicle_id": "veh_up32ab1234",
    "plate_number": "UP32AB1234",
    "vehicle_type": "car",
    "trajectory": [
      {"id":"traj_up32_001","sequence":1,"camera_id":"CAM_01","latitude":26.836,"longitude":80.915,"timestamp":"2026-09-08T10:30:00+00:00","dwell_time":20.9},
      {"id":"traj_up32_002","sequence":2,"camera_id":"CAM_02","latitude":26.842,"longitude":80.923,"timestamp":"2026-09-08T10:35:00+00:00","dwell_time":15.2},
      {"id":"traj_up32_003","sequence":3,"camera_id":"CAM_03","latitude":26.848,"longitude":80.931,"timestamp":"2026-09-08T10:40:00+00:00","dwell_time":26.8},
      {"id":"traj_up32_004","sequence":4,"camera_id":"CAM_04","latitude":26.854,"longitude":80.939,"timestamp":"2026-09-08T10:45:00+00:00","dwell_time":18.1},
      {"id":"traj_up32_005","sequence":5,"camera_id":"CAM_05","latitude":26.86,"longitude":80.947,"timestamp":"2026-09-08T10:50:00+00:00","dwell_time":22.7}
    ]
  },
  {
    "vehicle_id": "veh_dl8caf5031",
    "plate_number": "DL8CAF5031",
    "vehicle_type": "car",
    "trajectory": [
      {"id":"traj_dl8_001","sequence":1,"camera_id":"CAM_01","latitude":26.869,"longitude":80.899,"timestamp":"2026-09-08T10:40:00+00:00","dwell_time":17.8},
      {"id":"traj_dl8_002","sequence":2,"camera_id":"CAM_02","latitude":26.865,"longitude":80.911,"timestamp":"2026-09-08T10:46:00+00:00","dwell_time":21.5},
      {"id":"traj_dl8_003","sequence":3,"camera_id":"CAM_03","latitude":26.861,"longitude":80.923,"timestamp":"2026-09-08T10:52:00+00:00","dwell_time":14.3},
      {"id":"traj_dl8_004","sequence":4,"camera_id":"CAM_04","latitude":26.857,"longitude":80.935,"timestamp":"2026-09-08T10:58:00+00:00","dwell_time":19.9},
      {"id":"traj_dl8_005","sequence":5,"camera_id":"CAM_05","latitude":26.853,"longitude":80.947,"timestamp":"2026-09-08T11:04:00+00:00","dwell_time":16.2}
    ]
  },
  {
    "vehicle_id": "veh_hr26gh8765",
    "plate_number": "HR26GH8765",
    "vehicle_type": "suv",
    "trajectory": [
      {"id":"traj_hr26_001","sequence":1,"camera_id":"CAM_01","latitude":26.853,"longitude":80.97,"timestamp":"2026-09-08T10:50:00+00:00","dwell_time":24.1},
      {"id":"traj_hr26_002","sequence":2,"camera_id":"CAM_02","latitude":26.85,"longitude":80.958,"timestamp":"2026-09-08T10:56:00+00:00","dwell_time":18.8},
      {"id":"traj_hr26_003","sequence":3,"camera_id":"CAM_03","latitude":26.847,"longitude":80.946,"timestamp":"2026-09-08T11:02:00+00:00","dwell_time":22.6},
      {"id":"traj_hr26_004","sequence":4,"camera_id":"CAM_04","latitude":26.844,"longitude":80.934,"timestamp":"2026-09-08T11:08:00+00:00","dwell_time":15.9},
      {"id":"traj_hr26_005","sequence":5,"camera_id":"CAM_05","latitude":26.841,"longitude":80.922,"timestamp":"2026-09-08T11:14:00+00:00","dwell_time":20.7}
    ]
  }
]

async def main():
    engine = create_async_engine(settings.DATABASE_URL, echo=False, future=True)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with async_session() as session:
        for vdata in PAYLOAD:
            vid = vdata["vehicle_id"]
            
            # Idempotency: Delete old demo data for this vehicle
            await session.execute(delete(CameraTransition).where(CameraTransition.vehicle_id == vid, CameraTransition.source == "demo"))
            await session.execute(delete(TrajectoryEvent).where(TrajectoryEvent.vehicle_id == vid, TrajectoryEvent.source == "demo"))
            
            # Try to fetch existing vehicle, else create
            res = await session.execute(select(Vehicle).where(Vehicle.id == vid))
            v = res.scalar_one_or_none()
            if not v:
                v = Vehicle(
                    id=vid,
                    plate_number=vdata["plate_number"],
                    vehicle_type=vdata["vehicle_type"],
                    source="demo"
                )
                session.add(v)
            elif v.source != "demo":
                print(f"Skipping {vid} because it is not a demo vehicle (source={v.source}).")
                continue
                
            await session.commit()
            
            last_event = None
            inserted_trans = 0
            
            for ev in vdata["trajectory"]:
                ts = dateutil.parser.parse(ev["timestamp"])
                
                # We use the generic DEMO_CAM_X IDs for these demo events
                cam_id = f"DEMO_{ev['camera_id']}"
                
                te = TrajectoryEvent(
                    id=ev["id"],
                    vehicle_id=vid,
                    camera_id=cam_id,
                    timestamp=ts,
                    latitude=ev["latitude"],
                    longitude=ev["longitude"],
                    sequence_number=ev["sequence"],
                    dwell_time=ev["dwell_time"],
                    source="demo"
                )
                session.add(te)
                
                if last_event:
                    travel_time = max(1.0, (ts - last_event["timestamp"]).total_seconds())
                    dist_meters = calculate_distance_meters(last_event["latitude"], last_event["longitude"], ev["latitude"], ev["longitude"])
                    speed_kmh = (dist_meters / travel_time) * 3.6
                    impossible = 1 if speed_kmh > 200.0 else 0
                    
                    trans_id = f"trans_demo_{ev['id']}"
                    ct = CameraTransition(
                        id=trans_id,
                        vehicle_id=vid,
                        from_camera_id=f"DEMO_{last_event['camera_id']}",
                        to_camera_id=cam_id,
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
                last_event["timestamp"] = ts
                
            await session.commit()
            print(f"Inserted demo vehicle: {vid} with {len(vdata['trajectory'])} trajectories and {inserted_trans} transitions.")

if __name__ == "__main__":
    asyncio.run(main())
