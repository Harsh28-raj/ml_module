from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from typing import List, Optional

from app.database.database import get_db
from app.database.models import Vehicle, Detection, TrajectoryEvent
from pydantic import BaseModel

router = APIRouter(tags=["vehicles"])

from app.services.search import search_manager
import asyncio
from fastapi import BackgroundTasks

# Note: Search routes go before /{vehicle_id} to avoid matching
@router.get("/api/v1/search/vehicles")
async def search_vehicles(plate: str, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db)):
    # 1. Add to ActiveSearchManager for live events (auto-remove after 10 mins)
    search_manager.add_target(plate)
    
    def remove_after_delay():
        search_manager.remove_target(plate)
        
    async def delayed_remove():
        await asyncio.sleep(600)  # 10 minutes live subscription
        remove_after_delay()
        
    background_tasks.add_task(delayed_remove)
    
    # 2. Query historical data from DB
    result = await db.execute(select(Vehicle).where(Vehicle.plate_number.ilike(f"%{plate}%")))
    vehicles = result.scalars().all()
    
    return vehicles

@router.get("/api/v1/vehicles")
async def list_vehicles(skip: int = 0, limit: int = 50, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Vehicle).offset(skip).limit(limit))
    return result.scalars().all()

@router.get("/api/v1/vehicles/{vehicle_id}")
async def get_vehicle(vehicle_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Vehicle).where(Vehicle.id == vehicle_id))
    vehicle = result.scalar_one_or_none()
    if not vehicle:
        raise HTTPException(status_code=404, detail="Vehicle not found")
    return vehicle

@router.get("/api/v1/vehicles/{vehicle_id}/detections")
async def get_vehicle_detections(vehicle_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Detection).where(Detection.vehicle_id == vehicle_id).order_by(Detection.timestamp.desc()))
    return result.scalars().all()

@router.get("/api/v1/vehicles/{vehicle_id}/trajectory")
async def get_vehicle_trajectory(vehicle_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(TrajectoryEvent)
        .where(TrajectoryEvent.vehicle_id == vehicle_id)
        .order_by(TrajectoryEvent.sequence_number.asc())
    )
    return result.scalars().all()
