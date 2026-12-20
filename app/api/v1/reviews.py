"""Human verification preserves the original prediction and never merges identities."""
import re
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select, func, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import COOKIE, current_user
from app.database.database import get_db
from app.database.models import Detection, PlateReview
from app.services.filtering import get_source_filter
from app.services.alerts import alert_engine
from app.services.observation_store import ObservationSession

router = APIRouter(prefix='/api/v1/reviews', tags=['plate reviews'])


class ReviewInput(BaseModel):
    action: Literal['verify', 'unreadable', 'reopen']
    plate: str | None = Field(default=None, max_length=20)
    note: str = Field(min_length=3, max_length=500)
    expected_version: int = Field(ge=0)

    @model_validator(mode='after')
    def validate_review(self):
        self.note = self.note.strip()
        if len(self.note) < 3:
            raise ValueError('Explain the evidence for this review')
        if self.action == 'verify':
            self.plate = re.sub(r'[\s-]', '', (self.plate or '').upper())
            # Operators may verify uncommon formats; never silently normalize glyphs.
            if not re.fullmatch(r'[A-Z0-9]{6,12}', self.plate):
                raise ValueError('Enter 6–12 letters/digits from the actual plate')
        elif self.plate:
            raise ValueError('A plate is only supplied for a verify action')
        return self


def detection_view(detection):
    return {key: getattr(detection, key) for key in (
        'id', 'camera_id', 'timestamp', 'source', 'vehicle_type', 'plate_text',
        'plate_confidence', 'plate_evidence', 'verified_plate', 'review_status', 'review_version')}


@router.get('')
async def list_reviews(status: Literal['pending', 'verified', 'unreadable', 'all'] = 'pending',
                       camera: str | None = Query(None, max_length=100),
                       skip: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=100),
                       db: AsyncSession = Depends(get_db)):
    conditions = [get_source_filter(Detection)]
    if camera:
        conditions.append(Detection.camera_id == camera)
    if status != 'all':
        conditions.append(Detection.review_status == status)
    count = await db.scalar(select(func.count()).select_from(Detection).where(*conditions))
    rows = await db.scalars(select(Detection).where(*conditions)
                            .order_by(Detection.timestamp.desc(), Detection.id).offset(skip).limit(limit))
    return {'items': [detection_view(row) for row in rows], 'total': count,
            'skip': skip, 'limit': limit}


async def find_detection(db, detection_id, lock=False):
    statement = select(Detection).where(Detection.id == detection_id, get_source_filter(Detection))
    if lock:
        statement = statement.with_for_update()
    detection = (await db.execute(statement)).scalar_one_or_none()
    if detection is None:
        raise HTTPException(404, 'Detection not found')
    return detection


@router.get('/{detection_id}/history')
async def review_history(detection_id: str, db: AsyncSession = Depends(get_db)):
    await find_detection(db, detection_id)
    rows = await db.scalars(select(PlateReview).where(PlateReview.detection_id == detection_id)
                            .order_by(PlateReview.version))
    return list(rows)


@router.post('/{detection_id}')
async def save_review(detection_id: str, body: ReviewInput, request: Request,
                      db: AsyncSession = Depends(get_db)):
    user = current_user(request.cookies.get(COOKIE, ''))
    if not user:
        raise HTTPException(401, 'Sign in required')
    if user['role'] not in ('admin', 'operator'):
        raise HTTPException(403, 'Review permission required')
    detection = await find_detection(db, detection_id, lock=True)
    if detection.review_version != body.expected_version:
        raise HTTPException(409, 'Another reviewer changed this item. Refresh before saving.')
    previous = detection.verified_plate
    detection.review_version += 1
    detection.verified_plate = body.plate if body.action == 'verify' else None
    detection.review_status = {'verify': 'verified', 'unreadable': 'unreadable', 'reopen': 'pending'}[body.action]
    db.add(PlateReview(id=f'review_{uuid.uuid4().hex}', detection_id=detection.id,
                       reviewer=user['username'], action=body.action,
                       previous_plate=previous, corrected_plate=detection.verified_plate,
                       note=body.note, version=detection.review_version))
    if body.action == 'verify':
        await db.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))'),
                         {'key': f'plate:{detection.source}:{detection.verified_plate}'})
        await alert_engine.check_detection(ObservationSession(db), {
            'event_id': detection.event_id, 'camera_id': detection.camera_id, 'source': detection.source,
            'human_verified': True, 'plate': {'text': detection.verified_plate, 'confidence': None},
        }, detection.vehicle_id)
    await db.commit()
    return detection_view(detection)
