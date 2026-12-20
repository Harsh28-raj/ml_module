"""Exercise watchlist/review/alert workflow with real local DB transactions; roll back fixtures."""
import asyncio
from datetime import datetime, timedelta, timezone
import uuid

from fastapi import FastAPI
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.pool import NullPool

from app.api.v1.watchlist import router as watchlist
from app.api.v1.reviews import router as reviews
from app.api.v1.alerts import router as alerts
from app.config import settings
from app.core.auth import AccessMiddleware, router as auth
from app.database.database import get_db
from app.database.models import Detection, Alert, BlacklistedVehicle
from scripts.validation_auth import credentials


async def main():
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            async with AsyncSession(bind=connection, expire_on_commit=False, join_transaction_mode='create_savepoint') as db:
                marker = 'watchlistcheck_' + uuid.uuid4().hex
                plate = 'TEST' + uuid.uuid4().hex[:8].upper()
                expired_plate = 'TEST' + uuid.uuid4().hex[:8].upper()
                now = datetime.now(timezone.utc)
                for suffix in ['', '_expired']:
                    db.add(Detection(id=marker+suffix, event_id=marker+suffix, camera_id=marker,
                        timestamp=now, source='demo', review_status='pending', review_version=0))
                db.add(BlacklistedVehicle(plate_number=expired_plate, reason='Expired validation fixture', expires_at=now-timedelta(hours=1)))
                await db.commit()
                app = FastAPI(); app.add_middleware(AccessMiddleware)
                for router in [auth, watchlist, reviews, alerts]: app.include_router(router)
                async def session_override(): yield db
                app.dependency_overrides[get_db] = session_override
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test',
                                             headers={'X-Requested-With':'anpr-ui'}) as client:
                    assert (await client.get('/api/v1/watchlist')).status_code == 401
                    assert (await client.post('/api/v1/auth/login', json=credentials())).status_code == 200
                    body = {'plate_number':plate, 'reason':'Synthetic validation watchlist', 'expires_at':(now+timedelta(hours=1)).isoformat()}
                    response = await client.post('/api/v1/watchlist', json=body)
                    assert response.status_code == 200, response.text
                    body['reason'] = 'Updated synthetic watchlist reason'
                    assert (await client.post('/api/v1/watchlist', json=body)).status_code == 200
                    assert len((await client.get(f'/api/v1/watchlist/{plate}/history')).json()) == 2
                    review = {'action':'verify', 'plate':plate, 'note':'Synthetic source verification', 'expected_version':0}
                    assert (await client.post(f'/api/v1/reviews/{marker}', json=review)).status_code == 200
                    review['expected_version'] = 1
                    assert (await client.post(f'/api/v1/reviews/{marker}', json=review)).status_code == 200
                    expired_review = {**review, 'plate':expired_plate, 'expected_version':0}
                    assert (await client.post(f'/api/v1/reviews/{marker}_expired', json=expired_review)).status_code == 200
                    matches = list(await db.scalars(select(Alert).where(Alert.camera_id == marker)))
                    assert len(matches) == 1, 'Duplicate or expired entry generated an extra alert'
                    alert = matches[0]
                    assert alert.source == 'demo' and alert.metadata_json['verification'] == 'human'
                    path = f'/api/v1/alerts/{alert.id}'
                    assert (await client.patch(path+'/acknowledge')).status_code == 200
                    assert (await client.patch(path+'/acknowledge')).status_code == 200
                    assert len((await client.get(path+'/history')).json()) == 1
                    assert (await client.patch(path+'/resolve')).status_code == 200
                    assert len((await client.get(path+'/history')).json()) == 2
                    assert (await client.patch(path+'/acknowledge')).status_code == 409
                    await db.rollback()
                    assert (await client.post(f'/api/v1/watchlist/{plate}/remove', json={'reason':'Remove validation fixture'})).status_code == 200
                    assert len((await client.get(f'/api/v1/watchlist/{plate}/history')).json()) == 3
                    assert (await client.post('/api/v1/watchlist', json={**body, 'expires_at':(now-timedelta(hours=1)).isoformat()})).status_code == 422
            await transaction.rollback()
        print('PASS: watchlist audit/expiry, human review match, duplicate suppression, source, acknowledgment idempotency, resolution and action history; fixtures rolled back')
    finally:
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
