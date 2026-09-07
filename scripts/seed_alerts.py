import asyncio
import uuid
import sys
import os
from datetime import datetime, timezone, timedelta

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database.database import async_session_maker
from app.database.models import Alert

async def seed_alerts():
    async with async_session_maker() as db:
        alerts_data = [
            {
                "id": f"alert_{uuid.uuid4().hex[:8]}",
                "vehicle_id": "veh_efgh5678", # Match the vehicle in dummy data
                "camera_id": "CAM_02",
                "type": "IMPOSSIBLE_TRANSITION",
                "severity": "HIGH",
                "message": "Impossible transition detected: 250.0 km/h between CAM_01 and CAM_02",
                "metadata_json": {"speed": 250.0, "from": "CAM_01", "to": "CAM_02"},
                "source": "real",
                "created_at": datetime.now(timezone.utc) - timedelta(minutes=10)
            },
            {
                "id": f"alert_{uuid.uuid4().hex[:8]}",
                "vehicle_id": "veh_efgh5678",
                "camera_id": "CAM_01",
                "type": "SUSPICIOUS_DWELL",
                "severity": "MEDIUM",
                "message": "Vehicle dwelling for unusual amount of time.",
                "metadata_json": {"dwell_time_seconds": 600},
                "source": "real",
                "created_at": datetime.now(timezone.utc) - timedelta(minutes=5)
            },
             {
                "id": f"alert_{uuid.uuid4().hex[:8]}",
                "vehicle_id": "veh_xxxx9999",
                "camera_id": "CAM_04",
                "type": "BLACKLISTED_VEHICLE",
                "severity": "CRITICAL",
                "message": "Blacklisted vehicle plate detected.",
                "metadata_json": {"plate_number": "XYZ-999"},
                "source": "real",
                "created_at": datetime.now(timezone.utc)
            }
        ]
        
        for data in alerts_data:
            alert = Alert(**data)
            db.add(alert)
            
        await db.commit()
        print(f"Successfully seeded {len(alerts_data)} alerts into the database.")

if __name__ == "__main__":
    asyncio.run(seed_alerts())
