from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from typing import List
import uuid

from app.database.database import get_db
from app.database.models import Camera

from pydantic import BaseModel

router = APIRouter(prefix="/api/v1/cameras", tags=["cameras"])

# `x: str = None` is the Pydantic v1 spelling and does not make a field
# optional under v2 - the annotation stays `str`, so a NULL column fails
# response validation with a 500. Every one of these is nullable in the
# Camera model, so they have to be spelled `| None`.
class CameraCreate(BaseModel):
    camera_id: str
    name: str
    latitude: float | None = None
    longitude: float | None = None
    location: str | None = None
    stream_url: str | None = None

class CameraResponse(CameraCreate):
    id: str
    status: str | None = None

class CameraUpdate(BaseModel):
    name: str | None = None
    status: str | None = None
    stream_url: str | None = None

from app.services.filtering import get_source_filter

@router.get("", response_model=List[CameraResponse])
async def list_cameras(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Camera).where(get_source_filter(Camera)))
    return result.scalars().all()

@router.post("", response_model=CameraResponse)
async def create_camera(camera: CameraCreate, db: AsyncSession = Depends(get_db)):
    db_cam = Camera(id=f"cam_{uuid.uuid4().hex[:8]}", **camera.dict())
    db.add(db_cam)
    await db.commit()
    await db.refresh(db_cam)
    return db_cam

@router.get("/{camera_id}", response_model=CameraResponse)
async def get_camera(camera_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Camera).where(Camera.camera_id == camera_id))
    cam = result.scalar_one_or_none()
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")
    return cam

@router.patch("/{camera_id}", response_model=CameraResponse)
async def update_camera(camera_id: str, update_data: CameraUpdate, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Camera).where(Camera.camera_id == camera_id))
    cam = result.scalar_one_or_none()
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")
        
    for key, value in update_data.dict(exclude_unset=True).items():
        setattr(cam, key, value)
    
    await db.commit()
    await db.refresh(cam)
    return cam

@router.delete("/{camera_id}")
async def delete_camera(camera_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Camera).where(Camera.camera_id == camera_id))
    cam = result.scalar_one_or_none()
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")
    await db.delete(cam)
    await db.commit()
    return {"status": "deleted"}