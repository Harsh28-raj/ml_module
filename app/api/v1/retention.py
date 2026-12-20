"""Explicit, previewed detection-evidence cleanup; no automatic database deletion."""
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import logging
from pathlib import Path
import re
import time
from typing import Literal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import COOKIE, current_user, secret
from app.database.database import get_db
from app.database.models import Detection, PlateReview, VehicleEmbedding

router=APIRouter(prefix='/api/v1/retention',tags=['retention'])
USED_DIR=Path('state/retention-actions')


def admin(request):
    user=current_user(request.cookies.get(COOKIE,''))
    if not user or user['role']!='admin':raise HTTPException(403,'Administrator permission required')
    return user['username']


class PreviewInput(BaseModel):
    older_than_days:int=Field(default=30,ge=1,le=3650)
    source:Literal['demo','real']='demo'
    camera:str=Field(default='',max_length=100)
    include_verified:bool=False


class ApplyInput(BaseModel):
    token:str=Field(min_length=10,max_length=500000)


def sign(payload):
    encoded=base64.urlsafe_b64encode(json.dumps(payload,separators=(',',':')).encode()).decode()
    digest=hmac.new(secret(),b'retention:'+encoded.encode(),hashlib.sha256).hexdigest()
    return encoded+'.'+digest


def verify(token,username):
    try:
        encoded,digest=token.rsplit('.',1)
        expected=hmac.new(secret(),b'retention:'+encoded.encode(),hashlib.sha256).hexdigest()
        if not hmac.compare_digest(digest,expected):raise ValueError()
        payload=json.loads(base64.urlsafe_b64decode(encoded))
        if payload['username']!=username or not re.fullmatch('[a-f0-9]{32}',payload['nonce']):raise ValueError()
        if time.time()>payload['expires']:raise HTTPException(410,'Preview expired; generate a new preview')
        return payload
    except (ValueError,KeyError,TypeError):raise HTTPException(400,'Invalid cleanup preview')


def conditions(policy,cutoff):
    result=[Detection.timestamp<cutoff,Detection.source==policy['source']]
    if policy['camera']:result.append(Detection.camera_id==policy['camera'])
    if not policy['include_verified']:result.append(Detection.review_status!='verified')
    return result


@router.post('/preview')
async def preview_cleanup(body:PreviewInput,request:Request,db:AsyncSession=Depends(get_db)):
    username=admin(request);cutoff=datetime.now(timezone.utc)-timedelta(days=body.older_than_days)
    policy=body.model_dump()
    rows=(await db.execute(select(Detection.id,Detection.review_version).where(*conditions(policy,cutoff))
                            .order_by(Detection.timestamp,Detection.id).limit(501))).all()
    limited=len(rows)>500;rows=rows[:500];ids=[row.id for row in rows]
    reviews=await db.scalar(select(func.count()).select_from(PlateReview).where(PlateReview.detection_id.in_(ids))) if ids else 0
    embeddings=await db.scalar(select(func.count()).select_from(VehicleEmbedding).where(VehicleEmbedding.detection_id.in_(ids))) if ids else 0
    counts={'detections':len(ids),'review_entries':reviews,'embeddings':embeddings}
    token=sign({'username':username,'nonce':uuid.uuid4().hex,'expires':time.time()+600,
        'cutoff':cutoff.isoformat(),'policy':policy,'items':[[row.id,row.review_version] for row in rows]}) if ids else None
    return {'counts':counts,'limited':limited,'cutoff':cutoff,'token':token,'expires_in_seconds':600,
            'scope':'Database detections, their source crops, linked review entries and embeddings only. Job files/history, vehicle identities, alerts and trajectories are retained.'}


@router.post('/apply')
async def apply_cleanup(body:ApplyInput,request:Request,db:AsyncSession=Depends(get_db)):
    username=admin(request);payload=verify(body.token,username)
    ids=[row[0] for row in payload['items']]
    USED_DIR.mkdir(parents=True,exist_ok=True)
    action_file=USED_DIR/(payload['nonce']+'.json')
    try:
        with action_file.open('x',encoding='utf-8') as output:
            json.dump({'username':username,'status':'requested','timestamp':datetime.now(timezone.utc).isoformat()},output)
    except FileExistsError:raise HTTPException(409,'This preview was already used; generate a new preview')
    cutoff=datetime.fromisoformat(payload['cutoff'])
    rows=(await db.execute(select(Detection.id,Detection.review_version).where(Detection.id.in_(ids),
        *conditions(payload['policy'],cutoff)).with_for_update())).all()
    actual={row.id:row.review_version for row in rows}
    if actual!={row[0]:row[1] for row in payload['items']}:
        raise HTTPException(409,'Evidence changed since preview; generate a new preview')
    review_count=(await db.execute(delete(PlateReview).where(PlateReview.detection_id.in_(ids)))).rowcount
    embedding_count=(await db.execute(delete(VehicleEmbedding).where(VehicleEmbedding.detection_id.in_(ids)))).rowcount
    detection_count=(await db.execute(delete(Detection).where(Detection.id.in_(ids)))).rowcount
    await db.commit()
    result={'detections':detection_count,'review_entries':review_count,'embeddings':embedding_count}
    try:
        action_file.write_text(json.dumps({'username':username,'status':'completed','timestamp':datetime.now(timezone.utc).isoformat(),
                                           'counts':result,'policy':payload['policy']}),encoding='utf-8')
    except OSError:
        logging.getLogger(__name__).exception('Cleanup committed but local action summary could not be updated')
    return {'status':'completed','counts':result}
