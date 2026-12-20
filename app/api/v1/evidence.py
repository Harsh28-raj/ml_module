"""Search recorded evidence; verified journeys use reviewed exact plate matches."""
import re
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.database import get_db
from app.database.models import Detection, Camera
from app.services.filtering import get_source_filter

router = APIRouter(prefix='/api/v1/evidence', tags=['evidence'])


def evidence_view(row):
    evidence = row.plate_evidence or {}
    return {'id': row.id, 'camera_id': row.camera_id, 'timestamp': row.timestamp,
            'source': row.source, 'vehicle_type': row.vehicle_type,
            'original_plate': row.plate_text, 'verified_plate': row.verified_plate,
            'review_status': row.review_status, 'candidate_text': evidence.get('candidate_text'),
            'crop_image': evidence.get('crop_image'), 'confidence': row.plate_confidence}


def evidence_conditions(plate, source, camera, vehicle_type, verification, start, end):
    if any(t and t.tzinfo is None for t in (start, end)):
        raise HTTPException(422, 'Date filters must include a timezone')
    if start and end and start > end:
        raise HTTPException(422, 'Start must be before end')
    conditions = [get_source_filter(Detection)]
    if source:
        conditions.append(Detection.source == source)
    if verification != 'all':
        conditions.append(Detection.review_status == verification)
    text = re.sub(r'[\s-]', '', plate.upper())
    if text:
        if not re.fullmatch('[A-Z0-9]{1,20}', text):
            raise HTTPException(422, 'Use plate letters and numbers')
        if verification == 'verified':
            conditions.append(Detection.verified_plate.contains(text))
        else:
            conditions.append(or_(Detection.verified_plate.contains(text), Detection.plate_text.contains(text)))
    if camera:
        conditions.append(Detection.camera_id == camera)
    if vehicle_type:
        conditions.append(Detection.vehicle_type == vehicle_type)
    if start:
        conditions.append(Detection.timestamp >= start)
    if end:
        conditions.append(Detection.timestamp <= end)
    return conditions


@router.get('')
async def search_evidence(plate: str = Query('', max_length=20),
                          source: Literal['real', 'demo'] | None = None,
                          camera: str = Query('', max_length=100),
                          vehicle_type: str = Query('', max_length=40),
                          verification: Literal['verified', 'pending', 'unreadable', 'all'] = 'verified',
                          start: datetime | None = None, end: datetime | None = None,
                          skip: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100),
                          db: AsyncSession = Depends(get_db)):
    conditions = evidence_conditions(plate, source, camera, vehicle_type, verification, start, end)
    count = await db.scalar(select(func.count()).select_from(Detection).where(*conditions))
    rows = await db.scalars(select(Detection).where(*conditions)
                            .order_by(Detection.timestamp.desc(), Detection.id).offset(skip).limit(limit))
    return {'items': [evidence_view(row) for row in rows], 'total': count, 'skip': skip, 'limit': limit}


@router.get('/journey')
async def verified_journey(plate: str = Query(..., min_length=6, max_length=20),
                            source: Literal['real', 'demo'] = 'real',
                            db: AsyncSession = Depends(get_db)):
    text = re.sub(r'[\s-]', '', plate.upper())
    if not re.fullmatch('[A-Z0-9]{6,12}', text):
        raise HTTPException(422, 'Enter a complete verified plate')
    rows = (await db.execute(select(Detection, Camera.latitude, Camera.longitude)
        .outerjoin(Camera, Camera.camera_id == Detection.camera_id)
        .where(Detection.verified_plate == text, Detection.review_status == 'verified',
               Detection.source == source, get_source_filter(Detection))
        .order_by(Detection.timestamp, Detection.id).limit(201))).all()
    limited = len(rows) > 200
    sightings, segments, current = [], [], []
    previous_time = None
    for row, lat, lng in rows[:200]:
        valid = lat is not None and lng is not None and -90 <= lat <= 90 and -180 <= lng <= 180
        interval = (row.timestamp - previous_time).total_seconds() if row.timestamp and previous_time else None
        sightings.append({**evidence_view(row), 'latitude': lat if valid else None,
                          'longitude': lng if valid else None, 'seconds_since_previous': interval})
        previous_time = row.timestamp
        if valid:
            current.append([lng, lat])
        else:
            if len(current) >= 2:
                segments.append(current)
            current = []
    if len(current) >= 2:
        segments.append(current)
    return {'plate': text, 'source': source, 'sightings': sightings, 'limited': limited,
            'basis': 'Exact human-verified plate matches; straight lines connect recorded locations only.',
            'geojson': {'type': 'Feature', 'geometry': {'type': 'MultiLineString', 'coordinates': segments},
                        'properties': {'plate': text}}}
