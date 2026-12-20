"""Check viewport camera queries on the local schema, rolling back all fixtures."""
import asyncio
import uuid

from fastapi import FastAPI
import httpx
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.pool import NullPool

from app.api.v1.cameras import router
from app.config import settings
from app.database.database import get_db
from app.database.models import Camera


async def main():
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            async with AsyncSession(bind=connection, expire_on_commit=False, join_transaction_mode='create_savepoint') as db:
                prefix = 'mapcheck_' + uuid.uuid4().hex
                for suffix, lat, lng in [('zero', 0, 0), ('east', 1, 179), ('west', 1, -179), ('missing', None, None)]:
                    db.add(Camera(id=prefix + suffix, camera_id=prefix + suffix, name='Map fixture',
                                  latitude=lat, longitude=lng, source='demo', status='online',
                                  stream_url='rtsp://example.invalid/private'))
                await db.commit()
                app = FastAPI(); app.include_router(router)
                async def session_override():
                    yield db
                app.dependency_overrides[get_db] = session_override
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
                    response = await client.get('/api/v1/cameras/map?south=-1&north=1&west=-1&east=1')
                    assert response.status_code == 200, response.text
                    assert any(row['camera_id'] == prefix + 'zero' for row in response.json()['items'])
                    assert all('stream_url' not in row for row in response.json()['items'])
                    response = await client.get('/api/v1/cameras/map?south=0&north=2&west=170&east=-170')
                    ids = {row['camera_id'] for row in response.json()['items']}
                    assert {prefix + 'east', prefix + 'west'} <= ids
                    assert prefix + 'zero' not in ids
                    assert response.json()['missing_coordinates'] >= 1
                    assert (await client.get('/api/v1/cameras/map?south=10&north=-10')).status_code == 422
                    assert (await client.get('/api/v1/cameras/map?west=181')).status_code == 422
                    assert (await client.post('/api/v1/cameras', json={'camera_id': prefix, 'name': 'invalid', 'latitude': 95})).status_code == 422
            await transaction.rollback()
        print('PASS: viewport, zero coordinates, antimeridian, missing coordinates, hidden stream URL and input validation; fixtures rolled back')
    finally:
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
