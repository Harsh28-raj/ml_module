"""Test explicit cleanup on unique synthetic old evidence only; roll back DB fixtures."""
import asyncio
from datetime import datetime,timedelta,timezone
from pathlib import Path
import tempfile
import uuid

from fastapi import FastAPI
import httpx
from sqlalchemy import select,func
from sqlalchemy.ext.asyncio import create_async_engine,AsyncSession
from sqlalchemy.pool import NullPool

from app.api.v1 import retention
from app.config import settings
from app.core.auth import AccessMiddleware,router as auth
from app.database.database import get_db
from app.database.models import Detection,PlateReview
from scripts.validation_auth import credentials


async def main():
    engine=create_async_engine(settings.DATABASE_URL,poolclass=NullPool)
    original=retention.USED_DIR
    try:
        with tempfile.TemporaryDirectory(prefix='anpr-retention-test-') as temporary:
            retention.USED_DIR=Path(temporary)
            async with engine.connect() as connection:
                transaction=await connection.begin()
                async with AsyncSession(bind=connection,expire_on_commit=False,join_transaction_mode='create_savepoint') as db:
                    marker='retentioncheck_'+uuid.uuid4().hex
                    old=datetime.now(timezone.utc)-timedelta(days=60)
                    for suffix,status in [('', 'pending'),('_verified','verified')]:
                        db.add(Detection(id=marker+suffix,event_id=marker+suffix,camera_id=marker,
                            timestamp=old,source='demo',review_status=status,review_version=0))
                    db.add(PlateReview(id=marker,detection_id=marker,reviewer='synthetic',action='reopen',
                        note='Synthetic retention fixture',version=0))
                    await db.commit()
                    app=FastAPI();app.add_middleware(AccessMiddleware);app.include_router(auth);app.include_router(retention.router)
                    async def session_override():yield db
                    app.dependency_overrides[get_db]=session_override
                    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test',headers={'X-Requested-With':'anpr-ui'}) as client:
                        assert (await client.post('/api/v1/auth/login',json=credentials())).status_code==200
                        policy={'older_than_days':30,'source':'demo','camera':marker,'include_verified':False}
                        preview=await client.post('/api/v1/retention/preview',json=policy)
                        assert preview.status_code==200,preview.text
                        assert preview.json()['counts']=={'detections':1,'review_entries':1,'embeddings':0}
                        token=preview.json()['token']
                        assert (await client.post('/api/v1/retention/apply',json={'token':token+'x'})).status_code==400
                        item=await db.get(Detection,marker);item.review_version=1;await db.commit()
                        stale=await client.post('/api/v1/retention/apply',json={'token':token})
                        assert stale.status_code==409,stale.text
                        await db.rollback()
                        preview=await client.post('/api/v1/retention/preview',json=policy)
                        token=preview.json()['token']
                        applied=await client.post('/api/v1/retention/apply',json={'token':token})
                        assert applied.status_code==200,applied.text
                        assert applied.json()['counts']['detections']==1
                        assert await db.scalar(select(Detection.id).where(Detection.id==marker)) is None
                        assert await db.scalar(select(Detection.id).where(Detection.id==marker+'_verified')) is not None
                        assert await db.scalar(select(func.count()).select_from(PlateReview).where(PlateReview.detection_id==marker))==0
                        assert (await client.post('/api/v1/retention/apply',json={'token':token})).status_code==409
                await transaction.rollback()
        print('PASS: scoped preview, verified exclusion, signature, stale review protection, explicit cleanup, linked review removal and single-use token; fixtures rolled back')
    finally:
        retention.USED_DIR=original
        await engine.dispose()


if __name__=='__main__':asyncio.run(main())
