"""Check calibration versions, invalid geometry and idempotent crossing storage; roll back fixtures."""
import asyncio
import uuid

from fastapi import FastAPI
import httpx
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.pool import NullPool
from sqlalchemy.dialects.postgresql import insert

from app.api.v1.cameras import router as cameras
from app.api.v1.analytics import router as analytics
from app.config import settings
from app.database.database import get_db
from app.database.models import Camera, LineCrossing


async def main():
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            async with AsyncSession(bind=connection, expire_on_commit=False, join_transaction_mode='create_savepoint') as db:
                marker = 'calibrationcheck_' + uuid.uuid4().hex
                db.add(Camera(id=marker, camera_id=marker, name='Calibration fixture', source='demo'))
                await db.commit()
                app = FastAPI(); app.include_router(cameras); app.include_router(analytics)
                async def session_override():
                    yield db
                app.dependency_overrides[get_db] = session_override
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
                    path = f'/api/v1/cameras/{marker}/calibration'
                    original = (await client.get(path)).json()
                    assert original['version'] == 0 and not original['calibration']['enabled']
                    body = {'expected_version': 0, 'calibration': {'enabled': True,
                        'reference_width': 100, 'reference_height': 100,
                        'lines': [{'id': 'entry', 'name': 'Entry', 'points': [{'x': .2, 'y': .5}, {'x': .8, 'y': .5}]}]}}
                    saved = await client.post(path, json=body)
                    assert saved.status_code == 200, saved.text
                    assert saved.json()['version'] == 1
                    assert (await client.post(path, json=body)).status_code == 409
                    await db.rollback()
                    body['expected_version'] = 1
                    body['calibration']['lines'][0]['points'][0]['x'] = 2
                    assert (await client.post(path, json=body)).status_code == 422
                    row = {'id': marker, 'job_id': marker, 'camera_id': marker, 'track_id': '1',
                           'line_id': 'entry', 'line_name': 'Entry', 'direction': 'negative_to_positive',
                           'video_time': 1.5, 'calibration_version': 1, 'source': 'demo'}
                    for _ in range(2):
                        await db.execute(insert(LineCrossing).values(**row).on_conflict_do_nothing(index_elements=['id']))
                    await db.commit()
                    counts = await client.get('/api/v1/analytics/line-crossings', params={'camera': marker})
                    assert counts.status_code == 200, counts.text
                    assert len(counts.json()['items']) == 1 and counts.json()['items'][0]['count'] == 1
            await transaction.rollback()
        print('PASS: opt-in default, calibration save/version conflict, invalid geometry, crossing replay and grouped counts; fixtures rolled back')
    finally:
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
