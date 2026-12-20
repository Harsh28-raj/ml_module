import re
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, text, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import COOKIE, current_user
from app.database.database import get_db
from app.database.models import BlacklistedVehicle, WatchlistAudit

router = APIRouter(prefix='/api/v1/watchlist', tags=['watchlist'])


def plate_text(value):
    plate = re.sub(r'[\s-]', '', value.upper())
    if not re.fullmatch('[A-Z0-9]{6,12}', plate):
        raise ValueError('Enter 6-12 letters and digits from the plate')
    return plate


class WatchlistInput(BaseModel):
    plate_number: str = Field(max_length=20)
    reason: str = Field(min_length=3, max_length=500)
    expires_at: datetime | None = None

    @field_validator('plate_number')
    @classmethod
    def valid_plate(cls, value):
        return plate_text(value)

    @field_validator('reason')
    @classmethod
    def valid_reason(cls, value):
        if len(value.strip()) < 3:
            raise ValueError('Explain the reason for the watchlist entry')
        return value.strip()

    @field_validator('expires_at')
    @classmethod
    def valid_expiry(cls, value):
        if value is not None and (value.tzinfo is None or value <= datetime.now(timezone.utc)):
            raise ValueError('Expiry must be a future time with a timezone')
        return value


class RemovalInput(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


def administrator(request):
    user = current_user(request.cookies.get(COOKIE, ''))
    if not user:
        raise HTTPException(401, 'Sign in required')
    if user['role'] != 'admin':
        raise HTTPException(403, 'Administrator permission required')
    return user['username']


def view(entry):
    return {'plate_number': entry.plate_number, 'reason': entry.reason,
            'expires_at': entry.expires_at.isoformat() if entry.expires_at else None}


@router.get('')
async def list_watchlist(skip: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=100), db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(select(BlacklistedVehicle).order_by(BlacklistedVehicle.plate_number).offset(skip).limit(limit))
    count = await db.scalar(select(func.count()).select_from(BlacklistedVehicle))
    return {'items': [view(entry) for entry in rows], 'total': count}


@router.post('')
async def save_watchlist(body: WatchlistInput, request: Request, db: AsyncSession = Depends(get_db)):
    reviewer = administrator(request)
    await db.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))'), {'key': 'watchlist:' + body.plate_number})
    entry = await db.get(BlacklistedVehicle, body.plate_number)
    before = view(entry) if entry else None
    if entry is None:
        entry = BlacklistedVehicle(plate_number=body.plate_number)
        db.add(entry)
    entry.reason, entry.expires_at = body.reason, body.expires_at
    db.add(WatchlistAudit(id=uuid.uuid4().hex, plate_number=body.plate_number, reviewer=reviewer,
                         action='update' if before else 'add', reason=body.reason, before=before, after=view(entry)))
    await db.commit()
    return view(entry)


@router.post('/{plate}/remove')
async def remove_watchlist(plate: str, body: RemovalInput, request: Request, db: AsyncSession = Depends(get_db)):
    reviewer = administrator(request)
    try:
        plate = plate_text(plate)
    except ValueError as error:
        raise HTTPException(422, str(error))
    if len(body.reason.strip()) < 3:
        raise HTTPException(422, 'Explain the reason for removal')
    await db.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))'), {'key': 'watchlist:' + plate})
    entry = await db.get(BlacklistedVehicle, plate)
    if entry is None:
        raise HTTPException(404, 'Watchlist entry not found')
    db.add(WatchlistAudit(id=uuid.uuid4().hex, plate_number=plate, reviewer=reviewer,
                         action='remove', reason=body.reason.strip(), before=view(entry), after=None))
    await db.delete(entry); await db.commit()
    return {'status': 'removed'}


@router.get('/{plate}/history')
async def watchlist_history(plate: str, db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(select(WatchlistAudit).where(WatchlistAudit.plate_number == plate.upper())
                            .order_by(WatchlistAudit.created_at.desc()).limit(100))
    return list(rows)
