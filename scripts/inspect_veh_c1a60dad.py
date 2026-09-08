import asyncio
import os
import sys
from dotenv import load_dotenv

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))

from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlalchemy import select, text
from app.config import settings

async def main():
    engine = create_async_engine(settings.DATABASE_URL, echo=False, future=True)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    
    queries = [
        "SELECT id, plate_number, source FROM vehicles WHERE id = 'veh_c1a60dad'",
        "SELECT id, camera_id, sequence_number, timestamp, source FROM trajectory_events WHERE vehicle_id = 'veh_c1a60dad' ORDER BY sequence_number",
        "SELECT id, from_camera_id, to_camera_id, source FROM camera_transitions WHERE vehicle_id = 'veh_c1a60dad' ORDER BY entered_at",
        "SELECT id, camera_id, timestamp, source FROM detections WHERE vehicle_id = 'veh_c1a60dad' ORDER BY timestamp",
        "SELECT id, type, source FROM alerts WHERE vehicle_id = 'veh_c1a60dad'",
        "SELECT camera_id, latitude, longitude, source FROM cameras WHERE camera_id IN ('CAM_01','CAM_02','CAM_03','CAM_04','CAM_05')"
    ]
    
    async with async_session() as session:
        for q in queries:
            print(f"\n--- QUERY: {q}")
            result = await session.execute(text(q))
            rows = result.fetchall()
            print(f"Count: {len(rows)}")
            for row in rows[:10]: # Print up to 10 rows for brevity
                print(row)
            if len(rows) > 10:
                print("... (truncated)")

if __name__ == "__main__":
    asyncio.run(main())
