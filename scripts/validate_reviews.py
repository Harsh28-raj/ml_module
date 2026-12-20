"""Exercise the real review schema/API inside a transaction that is rolled back.

Run after migrations: python -m scripts.validate_reviews
No model loading and no permanent fixture or correction records.
"""
import asyncio
from datetime import datetime, timezone
import uuid

import httpx
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.pool import NullPool

from app.api.v1.reviews import router
from app.config import settings
from app.core.auth import AccessMiddleware, router as auth_router
from app.database.database import get_db
from app.database.models import Detection
from scripts.validation_auth import credentials


async def main():
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            async with AsyncSession(bind=connection, expire_on_commit=False,
                                    join_transaction_mode='create_savepoint') as db:
                app = FastAPI()
                app.add_middleware(AccessMiddleware)
                app.include_router(auth_router)
                app.include_router(router)
                async def session_override():
                    yield db
                app.dependency_overrides[get_db] = session_override
                fixture_id = 'review_check_' + uuid.uuid4().hex
                db.add(Detection(id=fixture_id, event_id=fixture_id, camera_id='REVIEW_TEST',
                                 timestamp=datetime.now(timezone.utc), source='demo',
                                 plate_text='KA03OO1234', plate_evidence={'candidate_text': 'KA03OO1234'},
                                 review_status='pending', review_version=0))
                await db.commit()
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                             base_url='http://local.test',
                                             headers={'X-Requested-With': 'anpr-ui'}) as client:
                    assert (await client.get('/api/v1/reviews')).status_code == 401
                    login = await client.post('/api/v1/auth/login', json=credentials())
                    assert login.status_code == 200
                    result = await client.get('/api/v1/reviews?status=pending&limit=100')
                    assert result.status_code == 200
                    body = {'action': 'verify', 'plate': 'KA03DO1234',
                            'note': 'Synthetic schema validation; rolled back', 'expected_version': 0}
                    response = await client.post(f'/api/v1/reviews/{fixture_id}', json=body)
                    assert response.status_code == 200, response.text
                    assert response.json()['plate_text'] == 'KA03OO1234'
                    assert response.json()['verified_plate'] == 'KA03DO1234'
                    stale = await client.post(f'/api/v1/reviews/{fixture_id}', json=body)
                    assert stale.status_code == 409
                    await db.rollback()  # release lock acquired by the rejected stale request
                    history = await client.get(f'/api/v1/reviews/{fixture_id}/history')
                    assert history.status_code == 200 and len(history.json()) == 1
                    assert history.json()[0]['corrected_plate'] == 'KA03DO1234'
                    reopen = await client.post(f'/api/v1/reviews/{fixture_id}', json={
                        'action': 'reopen', 'note': 'Reopen validation fixture', 'expected_version': 1})
                    assert reopen.status_code == 200 and reopen.json()['verified_plate'] is None
                    assert len((await client.get(f'/api/v1/reviews/{fixture_id}/history')).json()) == 2
            await transaction.rollback()
        print('PASS: authenticated review, original evidence, audit, stale-write conflict, reopen; fixture rolled back')
    finally:
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
