from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from typing import List
import uuid
import asyncio
from datetime import datetime, timezone
from urllib.parse import urlsplit

from app.database.database import get_db
from app.database.models import Camera

from pydantic import BaseModel, Field, computed_field
from sqlalchemy.exc import IntegrityError

router = APIRouter(prefix="/api/v1/cameras", tags=["cameras"])
_probe_slots = asyncio.Semaphore(2)


def allowed_stream_url(url):
    from app.config import settings
    try:
        target = urlsplit(url or '')
        return target.scheme in ('rtsp', 'http', 'https') and target.hostname in settings.STREAM_HOSTS
    except ValueError:
        return False


def probe_stream(url):
    """Open and read one frame; all capture work and cleanup stay on one thread."""
    import cv2
    cap = None
    try:
        cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG,
            [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000])
        if not cap.isOpened():
            return False
        ok, frame = cap.read()
        return bool(ok and frame is not None and frame.size)
    except Exception:
        return False
    finally:
        if cap is not None:
            cap.release()


async def limited_probe(url):
    # Keep the slot until the thread has finished, even if the HTTP request is cancelled.
    try:
        await asyncio.wait_for(_probe_slots.acquire(), timeout=1)
    except TimeoutError:
        raise HTTPException(429, 'Camera checks are busy; retry shortly')
    try:
        worker = asyncio.create_task(asyncio.to_thread(probe_stream, url))
        try:
            return await asyncio.shield(worker)
        except asyncio.CancelledError:
            await worker
            raise
    finally:
        _probe_slots.release()

# `x: str = None` is the Pydantic v1 spelling and does not make a field
# optional under v2 - the annotation stays `str`, so a NULL column fails
# response validation with a 500. Every one of these is nullable in the
# Camera model, so they have to be spelled `| None`.
class CameraCreate(BaseModel):
    camera_id: str
    name: str
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    location: str | None = None
    stream_url: str | None = None

class CameraResponse(CameraCreate):
    stream_url: str | None = Field(default=None, exclude=True)
    id: str
    status: str | None = None
    source: str | None = None

    @computed_field
    @property
    def stream_enabled(self) -> bool:
        return bool(self.stream_url)

class CameraUpdate(BaseModel):
    name: str | None = None
    status: str | None = None
    stream_url: str | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    location: str | None = None

from app.services.filtering import get_source_filter
from app.ml.calibration import Calibration


class CalibrationUpdate(BaseModel):
    expected_version: int = Field(ge=0)
    calibration: Calibration

@router.get("", response_model=List[CameraResponse])
async def list_cameras(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Camera).where(get_source_filter(Camera)))
    return result.scalars().all()


@router.get('/map')
async def map_cameras(south: float = Query(-90, ge=-90, le=90),
                      north: float = Query(90, ge=-90, le=90),
                      west: float = Query(-180, ge=-180, le=180),
                      east: float = Query(180, ge=-180, le=180),
                      status: str | None = Query(None, pattern='^(online|offline|degraded|active)$'),
                      limit: int = Query(1000, ge=1, le=5000),
                      db: AsyncSession = Depends(get_db)):
    """Viewport query; status is configured metadata, not a live reachability claim."""
    if south > north:
        raise HTTPException(422, 'South must be below north')
    base = [get_source_filter(Camera)]
    if status:
        base.append(Camera.status == status)
    located = [Camera.latitude.between(-90, 90), Camera.longitude.between(-180, 180)]
    longitude = Camera.longitude.between(west, east) if west <= east else or_(Camera.longitude >= west, Camera.longitude <= east)
    conditions = [*base, *located, Camera.latitude.between(south, north), longitude]
    total = await db.scalar(select(func.count()).select_from(Camera).where(*conditions))
    missing = await db.scalar(select(func.count()).select_from(Camera).where(*base,
        or_(Camera.latitude.is_(None), Camera.longitude.is_(None),
            Camera.latitude < -90, Camera.latitude > 90, Camera.longitude < -180, Camera.longitude > 180)))
    rows = (await db.execute(select(Camera).where(*conditions).order_by(Camera.camera_id).limit(limit))).scalars().all()
    return {'items': [CameraResponse.model_validate(row, from_attributes=True).model_dump() for row in rows],
            'total': total, 'missing_coordinates': missing, 'limited': total > limit}

@router.post("", response_model=CameraResponse)
async def create_camera(camera: CameraCreate, db: AsyncSession = Depends(get_db)):
    db_cam = Camera(id=f"cam_{uuid.uuid4().hex[:8]}", **camera.dict())
    db.add(db_cam)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Camera ID already exists")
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


@router.get('/{camera_id}/calibration')
async def get_calibration(camera_id: str, db: AsyncSession = Depends(get_db)):
    camera = await get_camera(camera_id, db)
    return {'camera_id': camera.camera_id, 'version': camera.calibration_version,
            'calibration': camera.calibration or Calibration().model_dump()}


@router.post('/{camera_id}/calibration')
async def save_calibration(camera_id: str, body: CalibrationUpdate, db: AsyncSession = Depends(get_db)):
    camera = (await db.execute(select(Camera).where(Camera.camera_id == camera_id).with_for_update())).scalar_one_or_none()
    if camera is None:
        raise HTTPException(404, 'Camera not found')
    if camera.calibration_version != body.expected_version:
        raise HTTPException(409, 'Calibration changed; refresh before saving')
    camera.calibration = body.calibration.model_dump()
    camera.calibration_version += 1
    await db.commit()
    return {'camera_id': camera.camera_id, 'version': camera.calibration_version,
            'calibration': camera.calibration}


@router.get('/{camera_id}/stream')
async def stream_camera(camera_id: str, db: AsyncSession = Depends(get_db)):
    """Authenticated MJPEG preview of an administrator-configured camera."""
    from app.services.camera_preview import PreviewSession, PreviewResponse
    camera = await get_camera(camera_id, db)
    if not allowed_stream_url(camera.stream_url):
        raise HTTPException(400, 'Camera stream host must be allowed in STREAM_HOSTS')
    session = PreviewSession.start(camera.stream_url)
    if session is None:
        raise HTTPException(429, 'Camera previews are busy; retry shortly')
    return PreviewResponse(session)



@router.post('/{camera_id}/probe')
async def probe_camera(camera_id: str, db: AsyncSession = Depends(get_db)):
    """Check one configured stream on demand without storing credentials or status."""
    camera = await get_camera(camera_id, db)
    if not camera.stream_url:
        status = 'not_configured'
    elif not allowed_stream_url(camera.stream_url):
        status = 'host_not_allowed'
    else:
        status = 'reachable' if await limited_probe(camera.stream_url) else 'unavailable'
    return {'camera_id': camera_id, 'status': status,
            'checked_at': datetime.now(timezone.utc).isoformat()}
