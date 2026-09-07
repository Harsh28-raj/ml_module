import asyncio
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app.database.database import async_session_maker
from app.database.models import Detection
from app.services.trajectory import trajectory_engine
from sqlalchemy.future import select

async def rebuild():
    async with async_session_maker() as session:
        # Get all real detections ordered by vehicle and timestamp
        result = await session.execute(
            select(Detection)
            .where(Detection.source == 'real')
            .order_by(Detection.vehicle_id, Detection.timestamp)
        )
        detections = result.scalars().all()
        
        print(f"Rebuilding trajectories for {len(detections)} detections...")
        
        for idx, det in enumerate(detections):
            print(f"Processing {idx+1}/{len(detections)} - Vehicle: {det.vehicle_id}")
            data = {
                "camera_id": det.camera_id,
                "timestamp": det.timestamp.isoformat(),
                "source": "real"
            }
            try:
                await trajectory_engine.update_trajectory(session, det.vehicle_id, data)
                print("  Success")
            except Exception as e:
                print(f"Failed to process detection {det.id}: {e}")
                
        print("Done rebuilding trajectories!")

if __name__ == '__main__':
    asyncio.run(rebuild())
