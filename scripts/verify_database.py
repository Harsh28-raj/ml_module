import asyncio
import sys
import os
import json
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlalchemy import select, func, text

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from app.config import settings
from app.database.models import (
    Camera, Vehicle, Detection, TrajectoryEvent, CameraTransition, Alert, VehicleEmbedding
)

engine = create_async_engine(settings.DATABASE_URL, echo=False, future=True)
async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

async def print_counts(session, model, name):
    res_real = await session.execute(select(func.count(model.id)).where(model.source == 'real'))
    real_count = res_real.scalar_one()
    
    res_demo = await session.execute(select(func.count(model.id)).where(model.source == 'demo'))
    demo_count = res_demo.scalar_one()
    
    print(f"{name:<20} | REAL: {real_count:<5} | DEMO: {demo_count:<5}")

async def verify():
    async with async_session() as session:
        print("========================================")
        print("DATABASE COUNTS BY SOURCE")
        print("========================================")
        await print_counts(session, Camera, "Cameras")
        await print_counts(session, Vehicle, "Vehicles")
        await print_counts(session, Detection, "Detections")
        await print_counts(session, TrajectoryEvent, "Trajectory Events")
        await print_counts(session, CameraTransition, "Camera Transitions")
        await print_counts(session, Alert, "Alerts")
        await print_counts(session, VehicleEmbedding, "Vehicle Embeddings")

        print("\n========================================")
        print("SPECIAL UP16OF8031 VERIFICATION")
        print("========================================")
        v_res = await session.execute(select(Vehicle).where(Vehicle.plate_number == 'UP16OF8031', Vehicle.source == 'demo'))
        veh = v_res.scalar_one_or_none()
        
        if not veh:
            print("ERROR: UP16OF8031 demo vehicle not found!")
            return
            
        print(f"vehicle_id   : {veh.id}")
        print(f"plate_number : {veh.plate_number}")
        print(f"source       : {veh.source}")
        
        t_res = await session.execute(
            select(TrajectoryEvent)
            .where(TrajectoryEvent.vehicle_id == veh.id)
            .order_by(TrajectoryEvent.sequence_number.asc())
        )
        trajs = t_res.scalars().all()
        print(f"trajectory_count : {len(trajs)}")
        
        print("Trajectory Points:")
        coords = []
        for t in trajs:
            print(f"  Seq {t.sequence_number}: {t.camera_id} @ {t.timestamp} | {t.latitude},{t.longitude}")
            coords.append([t.longitude, t.latitude])
            
        print("\nExpected GeoJSON:")
        print(json.dumps(coords))

if __name__ == "__main__":
    asyncio.run(verify())
