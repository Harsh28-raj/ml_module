from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from typing import List, Optional, Dict, Any

from app.database.database import get_db
from app.database.models import Vehicle, Detection, TrajectoryEvent, Camera, CameraTransition
from app.services.camera_metadata import get_camera_coordinates
from pydantic import BaseModel

router = APIRouter(tags=["vehicles"])

from app.services.search import search_manager
import asyncio
from fastapi import BackgroundTasks
from app.services.filtering import get_source_filter

# Note: Search routes go before /{vehicle_id} to avoid matching
@router.get("/api/v1/search/vehicles")
async def search_vehicles(plate: str = Query(..., min_length=1, max_length=32), db: AsyncSession = Depends(get_db)):
    # 1. Add to ActiveSearchManager for live events (auto-remove after 10 mins)
    search_manager.add_target(plate)
    
    # 2. Query historical data from DB
    result = await db.execute(
        select(Vehicle).where(Vehicle.plate_number.ilike(f"%{plate}%"), get_source_filter(Vehicle))
    )
    vehicles = result.scalars().all()
    
    return vehicles

@router.get("/api/v1/vehicles")
async def list_vehicles(skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=1000), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Vehicle).where(get_source_filter(Vehicle)).offset(skip).limit(limit))
    return result.scalars().all()

@router.get("/api/v1/vehicles/{vehicle_id}")
async def get_vehicle(vehicle_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Vehicle).where(Vehicle.id == vehicle_id, get_source_filter(Vehicle)))
    vehicle = result.scalar_one_or_none()
    if not vehicle:
        raise HTTPException(status_code=404, detail="Vehicle not found")
    return vehicle

@router.get("/api/v1/vehicles/{vehicle_id}/detections")
async def get_vehicle_detections(vehicle_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Detection).where(Detection.vehicle_id == vehicle_id, get_source_filter(Detection))
        .order_by(Detection.timestamp.desc())
    )
    return result.scalars().all()

@router.get("/api/v1/vehicles/{vehicle_id}/trajectory")
async def get_vehicle_trajectory(vehicle_id: str, db: AsyncSession = Depends(get_db)):
    # Fetch vehicle
    v_res = await db.execute(select(Vehicle).where(Vehicle.id == vehicle_id, get_source_filter(Vehicle)))
    vehicle = v_res.scalar_one_or_none()
    if not vehicle:
        raise HTTPException(status_code=404, detail="Vehicle not found")

    # Fetch trajectory events ordered by sequence
    result = await db.execute(
        select(TrajectoryEvent)
        .where(TrajectoryEvent.vehicle_id == vehicle_id, get_source_filter(TrajectoryEvent))
        .order_by(TrajectoryEvent.sequence_number.asc())
    )
    events = result.scalars().all()

    # Build map-ready response with GeoJSON coordinates
    points = []
    coordinates = []
    
    for ev in events:
        lat = ev.latitude
        lng = ev.longitude
        
        # Fallback to camera registry if coords are null in event
        if lat is None or lng is None:
            coords = get_camera_coordinates(ev.camera_id)
            lat = coords.get("lat", 0.0)
            lng = coords.get("lng", 0.0)

        point_data = {
            "id": ev.id,
            "vehicle_id": vehicle.id,
            "plate_number": vehicle.plate_number,
            "sequence": ev.sequence_number,
            "camera_id": ev.camera_id,
            "latitude": lat,
            "longitude": lng,
            "timestamp": ev.timestamp.isoformat() if ev.timestamp else None,
            "dwell_time": ev.dwell_time or 0.0
        }
        points.append(point_data)
        
        if lat is not None and lng is not None:
            coordinates.append([lng, lat])  # GeoJSON standard [lng, lat]

    geojson_linestring = {
        "type": "Feature",
        "geometry": {
            "type": "LineString",
            "coordinates": coordinates
        },
        "properties": {
            "vehicle_id": vehicle.id,
            "plate_number": vehicle.plate_number,
            "vehicle_type": vehicle.vehicle_type,
            "total_waypoints": len(points)
        }
    }

    return {
        "vehicle_id": vehicle.id,
        "plate_number": vehicle.plate_number,
        "vehicle_type": vehicle.vehicle_type,
        "total_sightings": len(points),
        "trajectory": points,
        "geojson": geojson_linestring
    }


@router.get("/api/v1/vehicles/{vehicle_id}/history")
async def get_vehicle_history(vehicle_id: str, db: AsyncSession = Depends(get_db)):
    await get_vehicle(vehicle_id, db)
    result = await db.execute(
        select(CameraTransition)
        .where(CameraTransition.vehicle_id == vehicle_id, get_source_filter(CameraTransition))
        .order_by(CameraTransition.entered_at.desc(), CameraTransition.id)
    )
    return result.scalars().all()

