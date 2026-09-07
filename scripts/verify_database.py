import asyncio
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app.database.database import async_session_maker
from app.database.models import Camera, Vehicle, Detection, VehicleEmbedding, TrajectoryEvent, CameraTransition, Alert

async def count_by_source(session: AsyncSession, model, name: str):
    real_count = await session.execute(select(func.count(model.id)).where(model.source == 'real'))
    demo_count = await session.execute(select(func.count(model.id)).where(model.source == 'demo'))
    print(f"{name:<20} | Real: {real_count.scalar() or 0:<6} | Demo: {demo_count.scalar() or 0:<6}")

async def verify():
    print("="*50)
    print("DATABASE VERIFICATION REPORT")
    print("="*50)
    
    async with async_session_maker() as session:
        print("\n1. Record Counts by Source")
        print("-" * 50)
        await count_by_source(session, Camera, "Cameras")
        await count_by_source(session, Vehicle, "Vehicles")
        await count_by_source(session, Detection, "Detections")
        await count_by_source(session, TrajectoryEvent, "TrajectoryEvents")
        await count_by_source(session, CameraTransition, "CameraTransitions")
        await count_by_source(session, Alert, "Alerts")

        print("\n2. Orphaned Data Checks")
        print("-" * 50)
        
        # Orphaned Detections (Detection -> Vehicle)
        result = await session.execute(
            select(func.count(Detection.id))
            .outerjoin(Vehicle, Detection.vehicle_id == Vehicle.id)
            .where(Vehicle.id == None)
            .where(Detection.vehicle_id != None)
        )
        orphaned_detections = result.scalar() or 0
        print(f"Orphaned Detections (invalid vehicle_id)    : {orphaned_detections}")

        # Orphaned Trajectories
        result = await session.execute(
            select(func.count(TrajectoryEvent.id))
            .outerjoin(Vehicle, TrajectoryEvent.vehicle_id == Vehicle.id)
            .where(Vehicle.id == None)
        )
        orphaned_trajectories = result.scalar() or 0
        print(f"Orphaned TrajectoryEvents (invalid vehicle) : {orphaned_trajectories}")

        # Orphaned Transitions
        result = await session.execute(
            select(func.count(CameraTransition.id))
            .outerjoin(Vehicle, CameraTransition.vehicle_id == Vehicle.id)
            .where(Vehicle.id == None)
        )
        orphaned_transitions = result.scalar() or 0
        print(f"Orphaned CameraTransitions (invalid vehicle): {orphaned_transitions}")

        print("\n3. Impossible Transitions (SIH Verification)")
        print("-" * 50)
        result = await session.execute(
            select(func.count(CameraTransition.id))
            .where(CameraTransition.impossible_transition == 1)
        )
        impossible = result.scalar() or 0
        print(f"Impossible Transitions Flagged (>200 km/h)  : {impossible}")
        
    print("\n" + "="*50)

if __name__ == "__main__":
    asyncio.run(verify())
